"""Tests for the assistant registry (Phase 1)."""

import tempfile
import unittest
from pathlib import Path

from blackbox.assistants.models import NotFoundError, ValidationError
from blackbox.assistants.registry import AssistantRegistry, ProviderRegistry
from blackbox.core.storage import JsonStore


class RegistryTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.providers = ProviderRegistry(JsonStore(root / "providers.json"))
        self.assistants = AssistantRegistry(JsonStore(root / "assistants.json"), self.providers)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _seed_provider(self, name: str = "ollama", type: str = "ollama", endpoint: str = "http://localhost:11434") -> None:
        self.providers.create({"name": name, "type": type, "endpoint": endpoint})

    def _seed_assistant(self, assistant_id: str = "swift_expert", provider: str = "ollama", model: str = "llama3") -> None:
        return self.assistants.create(
            {
                "id": assistant_id,
                "name": "Swift Expert",
                "provider": provider,
                "model": model,
                "capabilities": ["swift", "swiftui", "ios"],
            }
        )

    # -- providers -----------------------------------------------------------

    def test_provider_crud(self) -> None:
        self._seed_provider()
        provider = self.providers.get("ollama")
        self.assertIsNotNone(provider)
        assert provider is not None
        self.assertEqual(provider.type, "ollama")
        self.assertEqual(provider.endpoint, "http://localhost:11434")
        # public_dict never contains an api key value
        self.assertNotIn("api_key", provider.public_dict())

        self.providers.update("ollama", {"endpoint": "http://ollama.local:11434"})
        self.assertEqual(self.providers.get("ollama").endpoint, "http://ollama.local:11434")  # type: ignore[union-attr]

        self.providers.delete("ollama")
        self.assertIsNone(self.providers.get("ollama"))
        with self.assertRaises(NotFoundError):
            self.providers.delete("ollama")

    def test_provider_duplicate_rejected(self) -> None:
        self._seed_provider()
        with self.assertRaises(ValidationError):
            self.providers.create({"name": "ollama", "type": "ollama"})

    def test_provider_requires_type(self) -> None:
        with self.assertRaises(ValidationError):
            self.providers.create({"name": "bad", "type": ""})

    # -- assistants -----------------------------------------------------------

    def test_assistant_crud(self) -> None:
        self._seed_provider()
        assistant = self._seed_assistant()
        self.assertEqual(assistant.id, "swift_expert")
        self.assertEqual(assistant.capabilities, ["swift", "swiftui", "ios"])

        fetched = self.assistants.get("swift_expert")
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.name, "Swift Expert")

        updated = self.assistants.update("swift_expert", {"model": "qwen2.5-coder"})
        self.assertEqual(updated.model, "qwen2.5-coder")
        self.assertEqual(updated.name, "Swift Expert")

        self.assistants.delete("swift_expert")
        self.assertIsNone(self.assistants.get("swift_expert"))

    def test_assistant_requires_provider_and_model(self) -> None:
        self._seed_provider()
        with self.assertRaises(ValidationError):
            self.assistants.create({"id": "x", "name": "X", "provider": "ollama", "model": ""})
        with self.assertRaises(ValidationError):
            self.assistants.create({"id": "x", "name": "X", "provider": "", "model": "m"})

    def test_assistant_unknown_provider_rejected(self) -> None:
        self._seed_provider()
        with self.assertRaises(ValidationError):
            self.assistants.create({"id": "x", "name": "X", "provider": "nope", "model": "m"})

    def test_assistant_auto_id_from_name(self) -> None:
        self._seed_provider()
        assistant = self.assistants.create({"name": "Senior Swift Engineer", "provider": "ollama", "model": "m"})
        self.assertEqual(assistant.id, "senior_swift_engineer")

    def test_enable_disable(self) -> None:
        self._seed_provider()
        self._seed_assistant()
        self.assertTrue(self.assistants.get("swift_expert").enabled)  # type: ignore[union-attr]
        self.assistants.set_enabled("swift_expert", False)
        self.assertFalse(self.assistants.get("swift_expert").enabled)  # type: ignore[union-attr]
        ids = [a.id for a in self.assistants.list(include_disabled=False)]
        self.assertNotIn("swift_expert", ids)

    def test_capabilities_and_find(self) -> None:
        self._seed_provider()
        self._seed_assistant("swift_expert")
        self._seed_assistant("python_expert", provider="ollama", model="llama3")
        self.assistants.update("python_expert", {"capabilities": ["python", "data"]})
        self._seed_assistant("ios_reviewer", provider="ollama", model="llama3")
        self.assistants.update("ios_reviewer", {"capabilities": ["swift", "ios", "code_review"]})

        self.assertEqual(self.assistants.list_capabilities(), ["code_review", "data", "ios", "python", "swift", "swiftui"])

        all_match = self.assistants.find_by_capabilities(["swift", "ios"])
        self.assertEqual({a.id for a in all_match}, {"swift_expert", "ios_reviewer"})

        any_match = self.assistants.find_by_capabilities(["python", "swift"], any_of=True)
        self.assertEqual({a.id for a in any_match}, {"swift_expert", "python_expert", "ios_reviewer"})

        none = self.assistants.find_by_capabilities(["swift", "ruby"])
        self.assertEqual(none, [])

    def test_capabilities_case_insensitive(self) -> None:
        self._seed_provider()
        self._seed_assistant("swift_expert")
        self.assistants.update("swift_expert", {"capabilities": ["SWIFT", "iOS"]})
        matches = self.assistants.find_by_capabilities(["swift"])
        self.assertEqual(len(matches), 1)


if __name__ == "__main__":
    unittest.main()
