"""Tests for the delegation/task lifecycle (Phase 2)."""

import asyncio
import tempfile
import unittest
from pathlib import Path

from blackbox.assistants.models import NotFoundError, TaskError, ValidationError
from blackbox.assistants.providers import StubProvider
from blackbox.assistants.registry import AssistantRegistry, ProviderRegistry
from blackbox.assistants.tasks import TaskManager
from blackbox.core.storage import JsonStore


class TaskTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.providers = ProviderRegistry(JsonStore(root / "providers.json"))
        self.assistants = AssistantRegistry(JsonStore(root / "assistants.json"), self.providers)
        self.tasks = TaskManager(JsonStore(root / "tasks.json"), self.assistants, self.providers)

        self.providers.create({"name": "stub", "type": "stub", "options": {"reply": "done"}})
        self.assistants.create(
            {
                "id": "tester",
                "name": "Tester",
                "provider": "stub",
                "model": "stub-model",
                "system_prompt": "You test.",
            }
        )

    async def asyncTearDown(self) -> None:
        await self._drain()
        self._tmp.cleanup()

    async def _drain(self) -> None:
        for _ in range(50):
            active = self.tasks.active_count()
            if active == 0:
                return
            await asyncio.sleep(0.01)

    async def test_submit_and_complete(self) -> None:
        record = self.tasks.submit("tester", "write a test")
        self.assertEqual(record.status, "queued")
        await self._drain()

        final = self.tasks.get(record.task_id)
        self.assertIsNotNone(final)
        assert final is not None
        self.assertEqual(final.status, "completed")
        self.assertIsNotNone(final.started_at)
        self.assertIsNotNone(final.completed_at)
        self.assertIn("done", final.result or "")
        self.assertIsNone(final.error)

    async def test_get_missing_task(self) -> None:
        self.assertIsNone(self.tasks.get("nope"))

    async def test_unknown_assistant(self) -> None:
        with self.assertRaises(NotFoundError):
            self.tasks.submit("ghost", "hi")

    async def test_disabled_assistant_rejected(self) -> None:
        self.assistants.set_enabled("tester", False)
        with self.assertRaises(ValidationError):
            self.tasks.submit("tester", "hi")

    async def test_empty_task_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            self.tasks.submit("tester", "   ")

    async def test_cancel_queued(self) -> None:
        record = self.tasks.submit("tester", "hi")
        cancelled = self.tasks.cancel(record.task_id)
        self.assertEqual(cancelled.status, "cancelled")
        stored = self.tasks.get(record.task_id)
        self.assertEqual(stored.status, "cancelled")  # type: ignore[union-attr]

    async def test_cancel_completed_rejected(self) -> None:
        record = self.tasks.submit("tester", "hi")
        await self._drain()
        with self.assertRaises(TaskError):
            self.tasks.cancel(record.task_id)

    async def test_list_filters(self) -> None:
        first = self.tasks.submit("tester", "one")
        second = self.tasks.submit("tester", "two")
        await self._drain()

        all_tasks = self.tasks.list()
        self.assertGreaterEqual(len(all_tasks), 2)
        completed = self.tasks.list(status="completed")
        self.assertGreaterEqual(len(completed), 2)
        by_assistant = self.tasks.list(assistant_id="tester")
        self.assertGreaterEqual(len(by_assistant), 2)
        self.assertEqual(self.tasks.list(assistant_id="ghost"), [])
        self.assertIn(first.task_id, {t.task_id for t in self.tasks.list(limit=50)})
        self.assertIn(second.task_id, {t.task_id for t in self.tasks.list(limit=50)})

    async def test_timeout_fails_task(self) -> None:
        self.providers.update("stub", {"options": {"reply": "slow", "delay": 0.5}})
        record = self.tasks.submit("tester", "slow task", timeout=0.05)
        await asyncio.sleep(0.3)
        final = self.tasks.get(record.task_id)
        self.assertEqual(final.status, "failed")  # type: ignore[union-attr]
        self.assertIn("timed out", final.error or "")  # type: ignore[union-attr]

    async def test_max_depth_guard(self) -> None:
        self.tasks._max_depth = 1  # type: ignore[attr-defined]
        with self.assertRaises(TaskError):
            self.tasks.submit("tester", "deep task", depth=1)

    async def test_stub_provider_direct(self) -> None:
        provider = StubProvider(self.providers.get("stub"))  # type: ignore[arg-type]
        reply = await provider.complete(system_prompt="sys", user_prompt="user")
        self.assertIn("done", reply)


if __name__ == "__main__":
    unittest.main()
