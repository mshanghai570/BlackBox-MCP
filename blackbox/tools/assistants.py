"""MCP tools: configurable assistants, providers, and task delegation.

Registers on the shared FastMCP instance. All tools return structured JSON.
"""

from __future__ import annotations

import json
from typing import Any

from blackbox import mcp

from blackbox.assistants import (
    AssistantError,
    NotFoundError,
    ValidationError,
    build_registries,
    build_task_manager,
    json_response,
)

_providers, _assistants = build_registries()
_tasks = build_task_manager(assistants=_assistants, providers=_providers)


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


@mcp.tool()
def list_providers() -> str:
    """List configured providers and their safe, public configuration.

    API keys are never returned; only the name of the environment variable
    that supplies a key (if any) is shown.

    Returns:
        JSON: {"ok": true, "providers": [...]}
    """
    providers = [p.public_dict() for p in _providers.list()]
    return json_response({"ok": True, "count": len(providers), "providers": providers})


@mcp.tool()
def create_provider(name: str, type: str, endpoint: str = "", api_key_env: str = "", options: str = "{}") -> str:
    """Create a provider configuration.

    Secrets are NOT stored in the config: pass the NAME of an environment
    variable (e.g. 'MISTRAL_API_KEY') as api_key_env and the value will be
    resolved at request time from the server's environment.

    Args:
        name: Unique provider id (lowercase, '-' or '_' allowed).
        type: Provider type (stub, openai_compatible, ollama).
        endpoint: Base URL for the provider API.
        api_key_env: Environment variable name holding the API key.
        options: JSON object with provider-specific options (e.g. model, timeout).

    Returns:
        JSON result.
    """
    try:
        import json

        parsed = json.loads(options or "{}") if isinstance(options, str) else (options or {})
        if not isinstance(parsed, dict):
            raise ValidationError("options must be a JSON object")
        config = _providers.create(
            {"name": name, "type": type, "endpoint": endpoint, "api_key_env": api_key_env, "options": parsed}
        )
        return json_response({"ok": True, "provider": config.public_dict()})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def update_provider(name: str, endpoint: str = "", api_key_env: str = "", options: str = "") -> str:
    """Update an existing provider's endpoint, api_key_env, or options.

    Args:
        name: Existing provider id.
        endpoint: New base URL (empty leaves unchanged).
        api_key_env: New env-var name (empty leaves unchanged).
        options: JSON object merged into existing options.

    Returns:
        JSON result.
    """
    try:
        import json

        updates: dict[str, Any] = {}
        if endpoint:
            updates["endpoint"] = endpoint
        if api_key_env:
            updates["api_key_env"] = api_key_env
        if options:
            parsed = json.loads(options) if isinstance(options, str) else options
            if not isinstance(parsed, dict):
                raise ValidationError("options must be a JSON object")
            updates["options"] = parsed
        config = _providers.update(name, updates)
        return json_response({"ok": True, "provider": config.public_dict()})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def delete_provider(name: str) -> str:
    """Delete a provider configuration.

    Args:
        name: Provider id to delete.

    Returns:
        JSON result.
    """
    try:
        _providers.delete(name)
        return json_response({"ok": True, "deleted": name})
    except AssistantError as exc:
        return json_response({"ok": False, "error": str(exc)})


# ---------------------------------------------------------------------------
# Assistants
# ---------------------------------------------------------------------------


@mcp.tool()
def list_assistants(include_disabled: bool = False) -> str:
    """List configured assistants and their relevant configuration.

    Args:
        include_disabled: Also include disabled assistants (default False).

    Returns:
        JSON: {"ok": true, "assistants": [...]}
    """
    assistants = [a.public_dict() for a in _assistants.list(include_disabled=include_disabled)]
    return json_response({"ok": True, "count": len(assistants), "assistants": assistants})


@mcp.tool()
def get_assistant(assistant_id: str) -> str:
    """Return the complete configuration for one assistant.

    Args:
        assistant_id: Assistant id.

    Returns:
        JSON result.
    """
    assistant = _assistants.get(assistant_id)
    if assistant is None:
        return json_response({"ok": False, "error": f"assistant '{assistant_id}' not found"})
    return json_response({"ok": True, "assistant": assistant.public_dict()})


@mcp.tool()
def create_assistant(
    name: str,
    provider: str,
    model: str,
    assistant_id: str = "",
    description: str = "",
    system_prompt: str = "",
    temperature: float | None = None,
    max_tokens: int | None = None,
    capabilities: str = "[]",
    permissions: str = "[]",
    metadata: str = "{}",
) -> str:
    """Create a new assistant profile.

    The provider and model are independent and can be changed later without
    affecting the assistant's identity, name, or system prompt.

    Args:
        name: Human-readable assistant name.
        provider: Provider id (must already exist via create_provider).
        model: Model name for the assistant (provider-specific).
        assistant_id: Optional explicit id (defaults to a slug of name).
        description: Short description of the assistant's role.
        system_prompt: System prompt defining the assistant's behavior.
        temperature: Sampling temperature 0.0-2.0 (optional).
        max_tokens: Maximum tokens in the response (optional).
        capabilities: JSON list of capabilities, e.g. ['swift', 'ios'].
        permissions: JSON list of permissions, e.g. ['read_files'].
        metadata: JSON object of arbitrary metadata.

    Returns:
        JSON result.
    """
    try:
        import json

        assistant = _assistants.create(
            {
                "id": assistant_id,
                "name": name,
                "description": description,
                "provider": provider,
                "model": model,
                "system_prompt": system_prompt,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "capabilities": _json_list(capabilities, "capabilities"),
                "permissions": _json_list(permissions, "permissions"),
                "metadata": _json_dict(metadata, "metadata"),
            }
        )
        return json_response({"ok": True, "assistant": assistant.public_dict()})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def update_assistant(
    assistant_id: str,
    name: str = "",
    description: str = "",
    provider: str = "",
    model: str = "",
    system_prompt: str = "",
    temperature: float | None = None,
    max_tokens: int | None = None,
    capabilities: str = "",
    permissions: str = "",
    metadata: str = "",
    enabled: bool | None = None,
) -> str:
    """Modify an existing assistant.

    Provide only the fields to change; empty strings leave text fields
    unchanged. Use a special sentinel to clear optional values:
    temperature/max_tokens: pass 0 or -1 to reset to null.

    Args:
        assistant_id: Assistant id to update.
        name: New name.
        description: New description.
        provider: New provider id.
        model: New model name.
        system_prompt: New system prompt.
        temperature: New temperature (0.0-2.0); -1 clears.
        max_tokens: New max tokens; 0 clears.
        capabilities: JSON list replacing current capabilities.
        permissions: JSON list replacing current permissions.
        metadata: JSON object replacing current metadata.
        enabled: True/False to enable or disable.

    Returns:
        JSON result.
    """
    try:
        data: dict[str, Any] = {}
        if name:
            data["name"] = name
        if description:
            data["description"] = description
        if provider:
            data["provider"] = provider
        if model:
            data["model"] = model
        if system_prompt:
            data["system_prompt"] = system_prompt
        if temperature is not None:
            if temperature < 0:
                data["temperature"] = None
            else:
                data["temperature"] = temperature
        if max_tokens is not None:
            data["max_tokens"] = None if max_tokens <= 0 else max_tokens
        if capabilities:
            data["capabilities"] = _json_list(capabilities, "capabilities")
        if permissions:
            data["permissions"] = _json_list(permissions, "permissions")
        if metadata:
            data["metadata"] = _json_dict(metadata, "metadata")
        if enabled is not None:
            data["enabled"] = enabled
        if not data:
            raise ValidationError("no fields to update provided")
        assistant = _assistants.update(assistant_id, data)
        return json_response({"ok": True, "assistant": assistant.public_dict()})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def delete_assistant(assistant_id: str) -> str:
    """Delete an assistant profile.

    Args:
        assistant_id: Assistant id to delete.

    Returns:
        JSON result.
    """
    try:
        _assistants.delete(assistant_id)
        return json_response({"ok": True, "deleted": assistant_id})
    except AssistantError as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def enable_assistant(assistant_id: str) -> str:
    """Enable an assistant so it can receive delegated tasks.

    Args:
        assistant_id: Assistant id.

    Returns:
        JSON result.
    """
    return _toggle_assistant(assistant_id, True)


@mcp.tool()
def disable_assistant(assistant_id: str) -> str:
    """Disable an assistant; it will no longer accept delegated tasks.

    Args:
        assistant_id: Assistant id.

    Returns:
        JSON result.
    """
    return _toggle_assistant(assistant_id, False)


def _toggle_assistant(assistant_id: str, enabled: bool) -> str:
    try:
        assistant = _assistants.set_enabled(assistant_id, enabled)
        return json_response({"ok": True, "assistant": assistant.public_dict()})
    except AssistantError as exc:
        return json_response({"ok": False, "error": str(exc)})


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------


@mcp.tool()
def list_capabilities() -> str:
    """List all capabilities available across enabled assistants.

    Lets a lead agent discover which capability terms are in use so it can
    pick an appropriate assistant.

    Returns:
        JSON: {"ok": true, "capabilities": [...]}
    """
    return json_response({"ok": True, "capabilities": _assistants.list_capabilities()})


@mcp.tool()
def find_assistants(capabilities: str, any_of: bool = False, include_disabled: bool = False) -> str:
    """Find assistants whose capabilities match the given requirements.

    Capability-based discovery so a lead agent does not need to know every
    assistant's id.

    Args:
        capabilities: JSON list of required capability terms, e.g. ['swift', 'ios'].
        any_of: Match any capability instead of all (default all).
        include_disabled: Include disabled assistants in results.

    Returns:
        JSON result.
    """
    try:
        required = _json_list(capabilities, "capabilities")
    except AssistantError as exc:
        return json_response({"ok": False, "error": str(exc)})
    matches = _assistants.find_by_capabilities(required, any_of=any_of, include_disabled=include_disabled)
    return json_response(
        {"ok": True, "count": len(matches), "assistants": [a.public_dict() for a in matches]}
    )


# ---------------------------------------------------------------------------
# Delegation / tasks
# ---------------------------------------------------------------------------


@mcp.tool()
def delegate_task(
    assistant_id: str,
    task: str,
    context: str = "{}",
    timeout: float | None = None,
    depth: int = 0,
    mode: str = "delegate",
) -> str:
    """Delegate a task to a configured assistant and return a structured task id.

    The task runs asynchronously; poll get_task() for status. Task metadata
    includes task_id, assistant_id, status, timestamps, task, context, result
    and error.

    Args:
        assistant_id: Assistant id to delegate to.
        task: The task/instruction for the assistant.
        context: JSON object of additional context for the assistant.
        timeout: Per-task timeout in seconds (defaults to the global default).
        depth: Current delegation depth (advanced; leave 0 for top-level tasks).
        mode: Delegation mode (delegate, parallel, review, debate, pipeline).

    Returns:
        JSON: {"ok": true, "task": {...}} with task_id and status "queued".
    """
    try:
        import json

        ctx = _json_dict(context, "context")
        record = _tasks.submit(assistant_id=assistant_id, task=task, context=ctx, timeout=timeout, depth=depth)
        record.mode = mode
        _tasks._store.set(f"{_tasks._PREFIX}{record.task_id}", record.to_dict())
        return json_response({"ok": True, "task": record.public_dict()})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def get_task(task_id: str) -> str:
    """Return the current state/result of a delegated task.

    Args:
        task_id: Task id from delegate_task.

    Returns:
        JSON result.
    """
    record = _tasks.get(task_id)
    if record is None:
        return json_response({"ok": False, "error": f"task '{task_id}' not found"})
    return json_response({"ok": True, "task": record.public_dict()})


@mcp.tool()
def list_tasks(status: str = "", assistant_id: str = "", limit: int = 50) -> str:
    """List recent or active delegated tasks.

    Args:
        status: Filter by status (queued, running, completed, failed, cancelled).
        assistant_id: Filter by assistant id.
        limit: Maximum number of tasks to return (default 50).

    Returns:
        JSON result.
    """
    records = _tasks.list(status=status or None, assistant_id=assistant_id or None, limit=limit)
    return json_response({"ok": True, "count": len(records), "tasks": [t.public_dict() for t in records]})


@mcp.tool()
def cancel_task(task_id: str) -> str:
    """Cancel a queued or running task when possible.

    Args:
        task_id: Task id to cancel.

    Returns:
        JSON result.
    """
    try:
        record = _tasks.cancel(task_id)
        return json_response({"ok": True, "task": record.public_dict()})
    except AssistantError as exc:
        return json_response({"ok": False, "error": str(exc)})





@mcp.tool()
def parallel_task(assistant_ids: str, task: str, context: str = "{}", timeout: float | None = None, depth: int = 0) -> str:
    """Delegate the same task to multiple assistants in parallel.

    Args:
        assistant_ids: JSON list of assistant ids.
        task: The task/instruction for the assistants.
        context: JSON object of additional context.
        timeout: Per-task timeout in seconds.
        depth: Current delegation depth.

    Returns:
        JSON: {"ok": true, "tasks": [...]}
    """
    try:
        import json
        aids = _json_list(assistant_ids, "assistant_ids")
        records = asyncio.get_event_loop().run_until_complete(
            _tasks.parallel(aids, task, context=_json_dict(context, "context"), timeout=timeout, depth=depth + 1)
        )
        return json_response({"ok": True, "tasks": [r.public_dict() for r in records]})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def review_task(worker_id: str, reviewer_id: str, task: str, context: str = "{}", timeout: float | None = None, depth: int = 0) -> str:
    """Delegate a task to a worker, then have a reviewer critique the work.

    Args:
        worker_id: Assistant id for the worker.
        reviewer_id: Assistant id for the reviewer.
        task: The task/instruction.
        context: JSON object of additional context.
        timeout: Per-task timeout in seconds.
        depth: Current delegation depth.

    Returns:
        JSON: {"ok": true, "worker_task": {...}, "reviewer_task": {...}}
    """
    try:
        import json
        worker, reviewer = asyncio.get_event_loop().run_until_complete(
            _tasks.review(worker_id, reviewer_id, task, context=_json_dict(context, "context"), timeout=timeout, depth=depth + 1)
        )
        return json_response({"ok": True, "worker_task": worker.public_dict(), "reviewer_task": reviewer.public_dict()})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def debate_task(assistant_ids: str, task: str, context: str = "{}", timeout: float | None = None, depth: int = 0) -> str:
    """Delegate a task to multiple assistants for competing analyses.

    Args:
        assistant_ids: JSON list of assistant ids.
        task: The task/instruction.
        context: JSON object of additional context.
        timeout: Per-task timeout in seconds.
        depth: Current delegation depth.

    Returns:
        JSON: {"ok": true, "tasks": [...]}
    """
    try:
        import json
        aids = _json_list(assistant_ids, "assistant_ids")
        records = asyncio.get_event_loop().run_until_complete(
            _tasks.debate(aids, task, context=_json_dict(context, "context"), timeout=timeout, depth=depth + 1)
        )
        return json_response({"ok": True, "tasks": [r.public_dict() for r in records]})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def pipeline_task(assistant_ids: str, task: str, context: str = "{}", timeout: float | None = None, depth: int = 0) -> str:
    """Chain assistants where output from one becomes input to the next.

    Args:
        assistant_ids: JSON list of assistant ids in pipeline order.
        task: The initial task/instruction.
        context: JSON object of additional context.
        timeout: Per-task timeout in seconds.
        depth: Current delegation depth.

    Returns:
        JSON: {"ok": true, "tasks": [...]}
    """
    try:
        import json
        aids = _json_list(assistant_ids, "assistant_ids")
        records = asyncio.get_event_loop().run_until_complete(
            _tasks.pipeline(aids, task, context=_json_dict(context, "context"), timeout=timeout, depth=depth + 1)
        )
        return json_response({"ok": True, "tasks": [r.public_dict() for r in records]})
    except (AssistantError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def configure_task_manager(
    max_concurrent: int = 4,
    default_timeout: float = 600.0,
    max_depth: int = 3,
    max_spawned_agents: int = 10,
    require_command_approval: bool = False,
    require_file_write_approval: bool = False,
    require_destructive_approval: bool = True,
) -> str:
    """Configure task manager safety limits.

    Args:
        max_concurrent: Maximum concurrent tasks.
        default_timeout: Default timeout in seconds.
        max_depth: Maximum delegation depth.
        max_spawned_agents: Maximum spawned agents.
        require_command_approval: Require approval for command execution.
        require_file_write_approval: Require approval for file writes.
        require_destructive_approval: Require approval for destructive operations.

    Returns:
        JSON: {"ok": true, "config": {...}}
    """
    global _tasks
    from blackbox.assistants.tasks import TaskManager
    from blackbox.core.storage import get_store

    store = _tasks._store
    assistants = _tasks._assistants
    providers = _tasks._providers

    _tasks = TaskManager(
        store=store,
        assistants=assistants,
        providers=providers,
        max_concurrent=max_concurrent,
        default_timeout=default_timeout,
        max_depth=max_depth,
        max_spawned_agents=max_spawned_agents,
        require_command_approval=require_command_approval,
        require_file_write_approval=require_file_write_approval,
        require_destructive_approval=require_destructive_approval,
    )
    return json_response({
        "ok": True,
        "config": {
            "max_concurrent": max_concurrent,
            "default_timeout": default_timeout,
            "max_depth": max_depth,
            "max_spawned_agents": max_spawned_agents,
            "require_command_approval": require_command_approval,
            "require_file_write_approval": require_file_write_approval,
            "require_destructive_approval": require_destructive_approval,
        }
    })




@mcp.tool()
def request_task_approval(task_id: str, approval_type: str = "manual") -> str:
    """Request approval for a task (for human-in-the-loop workflows).

    Args:
        task_id: Task id to request approval for.
        approval_type: Type of approval (command, file_write, destructive, manual).

    Returns:
        JSON: {"ok": true, "approval": {...}}
    """
    task = _tasks.get(task_id)
    if task is None:
        return json_response({'ok': False, 'error': 'task not found'})
    approval = _tasks.request_approval(task_id, task.assistant_id, task.task, approval_type)
    return json_response({'ok': True, 'approval': approval})


@mcp.tool()
def resolve_approval(approval_id: str, approved: bool) -> str:
    """Approve or reject a pending approval request.

    Args:
        approval_id: Approval id to resolve.
        approved: True to approve, False to reject.

    Returns:
        JSON: {"ok": true, "approval": {...}}
    """
    result = _tasks.approve_task(approval_id, approved)
    return json_response(result)


@mcp.tool()
def list_pending_approvals() -> str:
    """List all pending approval requests.

    Returns:
        JSON: {"ok": true, "approvals": [...]}
    """
    approvals = _tasks.get_pending_approvals()
    return json_response({'ok': True, 'approvals': approvals, 'count': len(approvals)})

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _json_list(value: str, name: str) -> list[str]:
    import json

    if isinstance(value, list):
        parsed = value
    else:
        parsed = json.loads(value or "[]")
    if not isinstance(parsed, list):
        raise ValidationError(f"{name} must be a JSON list")
    items = [str(x).strip() for x in parsed if str(x).strip()]
    return list(dict.fromkeys(items))


def _json_dict(value: str, name: str) -> dict[str, Any]:
    import json

    if isinstance(value, dict):
        parsed = value
    else:
        parsed = json.loads(value or "{}")
    if not isinstance(parsed, dict):
        raise ValidationError(f"{name} must be a JSON object")
    return parsed
