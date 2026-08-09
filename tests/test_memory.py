import pathlib
"""Tests for the memory system."""

import unittest
from blackbox.memory.manager import MemoryManager
from blackbox.memory.models import MemoryEntry, ValidationError
from blackbox.core.storage import JsonStore


class MemoryTestCase(unittest.TestCase):
    def setUp(self):
        import tempfile, shutil
        self.tmpdir = pathlib.Path(tempfile.mkdtemp())
        self.store = JsonStore(self.tmpdir / "memory.json")
        self.memory = MemoryManager(self.store)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_write_and_get(self):
        entry = self.memory.write(
            category="project_facts",
            value={"language": "python"},
            project="/test/project",
            key="language",
            tags=["test"],
        )
        fetched = self.memory.get(entry.entry_id)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.category, "project_facts")
        self.assertEqual(fetched.value["language"], "python")

    def test_search_by_category(self):
        self.memory.write(category="bugs", value={"bug": "1"}, project="p1")
        self.memory.write(category="discoveries", value={"finding": "2"}, project="p1")
        results = self.memory.search(project="p1", category="bugs")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].category, "bugs")

    def test_search_by_tags(self):
        self.memory.write(category="recommendations", value={"r": "1"}, tags=["swift"])
        self.memory.write(category="recommendations", value={"r": "2"}, tags=["python"])
        results = self.memory.search(tags=["swift"])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].tags, ["swift"])

    def test_delete(self):
        entry = self.memory.write(category="user_instructions", value={"cmd": "test"})
        self.assertTrue(self.memory.delete(entry.entry_id))
        self.assertIsNone(self.memory.get(entry.entry_id))

    def test_list_categories(self):
        self.memory.write(category="bugs", value={})
        self.memory.write(category="discoveries", value={})
        cats = self.memory.list_categories()
        self.assertEqual(sorted(cats), ["bugs", "discoveries"])


if __name__ == "__main__":
    unittest.main()
