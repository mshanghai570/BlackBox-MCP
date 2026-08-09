"""TaskManager — executes delegated tasks against assistant/provider configs.

Runs tasks asynchronously (asyncio) so multiple assistants can work
simultaneously. Includes safeguards:

- max concurrent tasks
- per-task timeout
- maximum delegation depth
"""

from __future__ import annotations

import asyncio
import time
import traceback
from typing import Any

from blackbox.assistants.models import Assistant, DelegationMode, NotFoundError, Task, TaskError, ValidationError
from blackbox.assistants.providers import build_provider
from blackbox.assistants.registry import AssistantRegistry, ProviderRegistry
from blackbox.core.storage import JsonStore

DEFAULT_MAX_CONCURRENT = 4
DEFAULT_TASK_TIMEOUT = 600.0
DEFAULT_MAX_DEPTH = 3

DEFAULT_MAX_SPAWNED_AGENTS = 10
DEFAULT_DELEGATION_TIMEOUT = 1200.0


class TaskManager:
    """Persistent async task lifecycle for delegated work."""

    _PREFIX = "task::"

    def __init__(
        self,
        store: JsonStore,
        assistants: AssistantRegistry,
        providers: ProviderRegistry,
        max_concurrent: int = DEFAULT_MAX_CONCURRENT,
        default_timeout: float = DEFAULT_TASK_TIMEOUT,
        max_depth: int = DEFAULT_MAX_DEPTH,
        max_spawned_agents: int = DEFAULT_MAX_SPAWNED_AGENTS,
        require_command_approval: bool = False,
        require_file_write_approval: bool = False,
        require_destructive_approval: bool = True,
    ) -> None:
        self._store = store
        self._assistants = assistants
        self._providers = providers
        self._max_concurrent = max_concurrent
        self._default_timeout = default_timeout
        self._max_depth = max_depth
        self._max_spawned_agents = max_spawned_agents
        self._require_command_approval = require_command_approval
        self._require_file_write_approval = require_file_write_approval
        self._require_destructive_approval = require_destructive_approval
        self._running: dict[str, asyncio.Task] = {}
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._pending_approvals: dict[str, dict] = {}

    # -- public API ---------------------------------------------------------

    def submit(self, assistant_id: str, task: str, context: dict[str, Any] | None = None, timeout: float | None = None, depth: int = 0) -> Task:
        """Create and enqueue a delegated task; returns immediately with the queued Task."""
        assistant = self._assistants.get(assistant_id)
        if assistant is None:
            raise NotFoundError(f"assistant '{assistant_id}' not found")
        if not assistant.enabled:
            raise ValidationError(f"assistant '{assistant_id}' is disabled")
        if not task or not task.strip():
            raise ValidationError("task must not be empty")
        if depth >= self._max_depth:
            raise TaskError(f"maximum delegation depth ({self._max_depth}) reached")
        provider_config = self._providers.get(assistant.provider)
        if provider_config is None:
            raise TaskError(f"assistant '{assistant_id}' references unknown provider '{assistant.provider}'")

        effective_timeout = timeout if timeout is not None else self._default_timeout
        record = Task.new(
            assistant_id=assistant_id,
            task=task.strip(),
            context=dict(context or {}),
            timeout=effective_timeout,
            depth=depth,
        )
        self._store.set(f"{self._PREFIX}{record.task_id}", record.to_dict())
        self._running[record.task_id] = asyncio.create_task(
            self._run(record.task_id, assistant, provider_config, effective_timeout)
        )
        return record

    def get(self, task_id: str) -> Task | None:
        raw = self._store.get(f"{self._PREFIX}{task_id}")
        return Task.from_dict(raw) if raw is not None else None

    def list(self, status: str | None = None, assistant_id: str | None = None, limit: int = 50) -> list[Task]:
        raw = self._store.search(self._PREFIX)
        tasks = [Task.from_dict(v) for _, v in sorted(raw.items())]
        if status:
            tasks = [t for t in tasks if t.status == status]
        if assistant_id:
            tasks = [t for t in tasks if t.assistant_id == assistant_id]
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        return tasks[: max(1, limit)]

    def cancel(self, task_id: str) -> Task:
        record = self.get(task_id)
        if record is None:
            raise NotFoundError(f"task '{task_id}' not found")
        if record.status not in ("queued", "running"):
            raise TaskError(f"task '{task_id}' is already {record.status} and cannot be cancelled")
        record.status = "cancelled"
        record.completed_at = time.time()
        self._store.set(f"{self._PREFIX}{task_id}", record.to_dict())
        handle = self._running.pop(task_id, None)
        if handle is not None and not handle.done():
            handle.cancel()
        return record

    def active_count(self) -> int:
        raw = self._store.search(self._PREFIX)
        return sum(
            1 for _, v in raw.items() if v.get("status") in ("queued", "running")
        )

    # -- internals -----------------------------------------------------------


    def request_approval(self, task_id: str, assistant_id: str, task: str, approval_type: str) -> dict:
        approval_id = 'approval_%s' % uuid.uuid4().hex[:12]
        approval = {
            'approval_id': approval_id,
            'task_id': task_id,
            'assistant_id': assistant_id,
            'task': task[:500],
            'approval_type': approval_type,
            'status': 'pending',
            'created_at': time.time(),
        }
        self._pending_approvals[approval_id] = approval
        return approval

    def approve_task(self, approval_id: str, approved: bool) -> dict:
        approval = self._pending_approvals.get(approval_id)
        if not approval:
            return {'ok': False, 'error': 'approval not found'}
        approval['status'] = 'approved' if approved else 'rejected'
        approval['resolved_at'] = time.time()
        return {'ok': True, 'approval': approval}

    def get_pending_approvals(self) -> list[dict]:
        return [a for a in self._pending_approvals.values() if a['status'] == 'pending']

    def check_spawn_approval(self, assistant_id: str, task: str, context: dict[str, Any]) -> tuple[bool, str]:
        if self._require_command_approval and 'command' in task.lower():
            return False, f'Command execution requires approval for assistant {assistant_id}'
        if self._require_file_write_approval and 'write' in task.lower():
            return False, f'File write requires approval for assistant {assistant_id}'
        if self._require_destructive_approval and any(word in task.lower() for word in ['delete', 'remove', 'drop', 'truncate']):
            return False, f'Destructive operation requires approval for assistant {assistant_id}'
        return True, ''

    async def _run(self, task_id: str, assistant: Assistant, provider_config: Any, timeout: float) -> None:
        async with self._semaphore:
            record = self.get(task_id)
            if record is None or record.status == "cancelled":
                return
            record.status = "running"
            record.started_at = time.time()
            self._store.set(f"{self._PREFIX}{task_id}", record.to_dict())
            try:
                provider = build_provider(provider_config)
                result = await asyncio.wait_for(
                    provider.complete(
                        system_prompt=assistant.system_prompt,
                        user_prompt=self._compose_prompt(record.task, record.context),
                        temperature=assistant.temperature,
                        max_tokens=assistant.max_tokens,
                    ),
                    timeout=timeout,
                )
                record = self.get(task_id)
                if record is None or record.status == "cancelled":
                    return
                record.status = "completed"
                record.result = str(result)
                record.completed_at = time.time()
            except asyncio.TimeoutError:
                record = self.get(task_id)
                if record is not None and record.status != "cancelled":
                    record.status = "failed"
                    record.error = f"task timed out after {timeout:.0f}s"
                    record.completed_at = time.time()
            except Exception as exc:  # noqa: BLE001 - surface any provider failure
                record = self.get(task_id)
                if record is not None and record.status != "cancelled":
                    record.status = "failed"
                    record.error = str(exc) or exc.__class__.__name__
                    record.completed_at = time.time()
            finally:
                if record is not None:
                    self._store.set(f"{self._PREFIX}{task_id}", record.to_dict())
                self._running.pop(task_id, None)

    @staticmethod
    def _compose_prompt(task: str, context: dict[str, Any]) -> str:
        parts = [task]
        if context:
            import json

            parts.append("\n\nContext:\n" + json.dumps(context, ensure_ascii=False, indent=2))
        return "\n".join(parts)


    # -- delegation modes ----------------------------------------------------

    def delegate(self, assistant_id: str, task: str, context=None, timeout=None, depth=0):
        return self.submit(assistant_id, task, context=context, timeout=timeout, depth=depth)

    async def parallel(self, assistant_ids, task, context=None, timeout=None, depth=0):
        results = []
        for aid in assistant_ids:
            record = self.submit(aid, task, context=context, timeout=timeout, depth=depth+1)
            record.mode = 'parallel'
            self._store.set(f'{self._PREFIX}{record.task_id}', record.to_dict())
            results.append(record)
        return results

    async def review(self, worker_id, reviewer_id, task, context=None, timeout=None, depth=0):
        worker = self.submit(worker_id, task, context=context, timeout=timeout, depth=depth+1)
        worker.mode = 'review'
        self._store.set(f'{self._PREFIX}{worker.task_id}', worker.to_dict())
        review_context = dict(context or {})
        review_context['worker_task_id'] = worker.task_id
        reviewer = self.submit(reviewer_id, task, context=review_context, timeout=timeout, depth=depth+1)
        reviewer.mode = 'review'
        self._store.set(f'{self._PREFIX}{reviewer.task_id}', reviewer.to_dict())
        return worker, reviewer

    async def debate(self, assistant_ids, task, context=None, timeout=None, depth=0):
        results = []
        for aid in assistant_ids:
            record = self.submit(aid, task, context=context, timeout=timeout, depth=depth+1)
            record.mode = 'debate'
            self._store.set(f'{self._PREFIX}{record.task_id}', record.to_dict())
            results.append(record)
        return results

    async def pipeline(self, assistant_ids, task, context=None, timeout=None, depth=0):
        results = []
        current_task = task
        for idx, aid in enumerate(assistant_ids):
            step_context = dict(context or {})
            step_context['pipeline_step'] = idx + 1
            step_context['pipeline_total'] = len(assistant_ids)
            if results:
                previous = results[-1]
                step_context['previous_output'] = previous.result
                step_context['previous_task_id'] = previous.task_id
                step_context['previous_assistant_id'] = previous.assistant_id
                current_task = task + '\n\n[Previous step output from ' + previous.assistant_id + ']:\n' + str(previous.result)
            record = self.submit(aid, current_task, context=step_context, timeout=timeout, depth=depth+1)
            record.mode = 'pipeline'
            record.context['pipeline_step'] = idx + 1
            if results:
                record.context['previous_task_id'] = results[-1].task_id
            self._store.set(f'{self._PREFIX}{record.task_id}', record.to_dict())
            results.append(record)
        return results


def build_task_manager(
    store: JsonStore | None = None,
    assistants: AssistantRegistry | None = None,
    providers: ProviderRegistry | None = None,
    max_concurrent: int = DEFAULT_MAX_CONCURRENT,
    default_timeout: float = DEFAULT_TASK_TIMEOUT,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_spawned_agents: int = DEFAULT_MAX_SPAWNED_AGENTS,
    require_command_approval: bool = False,
    require_file_write_approval: bool = False,
    require_destructive_approval: bool = True,
) -> TaskManager:
    from blackbox.assistants.registry import build_registries
    from blackbox.core.storage import get_store

    if assistants is None or providers is None:
        built_providers, built_assistants = build_registries()
        providers = providers or built_providers
        assistants = assistants or built_assistants
    return TaskManager(
        store or get_store("tasks"),
        assistants,
        providers,
        max_concurrent=max_concurrent,
        default_timeout=default_timeout,
        max_depth=max_depth,
        max_spawned_agents=max_spawned_agents,
        require_command_approval=require_command_approval,
        require_file_write_approval=require_file_write_approval,
        require_destructive_approval=require_destructive_approval,
    )