"""Tests for delegation modes."""

import asyncio
import unittest
from blackbox.assistants.models import ProviderConfig
from blackbox.assistants.registry import AssistantRegistry, ProviderRegistry
from blackbox.assistants.tasks import TaskManager
from blackbox.core.storage import JsonStore
from pathlib import Path


class DelegationModesTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path("test_data_delegation")
        self.root.mkdir(exist_ok=True)
        self.providers = ProviderRegistry(JsonStore(self.root / "providers.json"))
        self.assistants = AssistantRegistry(JsonStore(self.root / "assistants.json"), self.providers)
        self.tasks = TaskManager(JsonStore(self.root / "tasks.json"), self.assistants, self.providers)

        provider = self.providers.create({
            "name": "stub",
            "type": "stub",
        })
        self.worker = self.assistants.create({
            "name": "Worker",
            "provider": "stub",
            "model": "stub-model",
        })
        self.reviewer = self.assistants.create({
            "name": "Reviewer",
            "provider": "stub",
            "model": "stub-model",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)

    def test_parallel_delegation(self):
        asyncio.get_event_loop().run_until_complete(
            self.tasks.parallel([self.worker.id, self.worker.id], "test task")
        )
        all_tasks = self.tasks.list()
        self.assertEqual(len(all_tasks), 2)
        self.assertEqual(all_tasks[0].mode, "parallel")
        self.assertEqual(all_tasks[1].mode, "parallel")

    def test_review_delegation(self):
        worker_task, reviewer_task = asyncio.get_event_loop().run_until_complete(
            self.tasks.review(self.worker.id, self.reviewer.id, "review this")
        )
        self.assertEqual(worker_task.mode, "review")
        self.assertEqual(reviewer_task.mode, "review")
        self.assertIn("worker_task_id", reviewer_task.context)

    def test_debate_delegation(self):
        records = asyncio.get_event_loop().run_until_complete(
            self.tasks.debate([self.worker.id, self.reviewer.id], "debate topic")
        )
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].mode, "debate")
        self.assertEqual(records[1].mode, "debate")

    def test_pipeline_delegation(self):
        aids = [self.worker.id, self.reviewer.id]
        records = asyncio.get_event_loop().run_until_complete(
            self.tasks.pipeline(aids, "pipeline task")
        )
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].mode, "pipeline")
        self.assertEqual(records[1].mode, "pipeline")
        self.assertEqual(records[1].context.get("pipeline_step"), 2)


if __name__ == "__main__":
    unittest.main()
