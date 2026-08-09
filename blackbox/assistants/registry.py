"""Persistent registries for providers and assistants (backed by local JSON stores)."""

from __future__ import annotations

import threading
from typing import Any

from blackbox.assistants.models import Assistant, AssistantError, NotFoundError, ProviderConfig, ValidationError
from blackbox.core.storage import JsonStore


class ProviderRegistry:
    """CRUD over provider configurations."""

    _PREFIX = "provider::"

    def __init__(self, store: JsonStore) -> None:
        self._store = store
        self._lock = threading.RLock()

    def list(self) -> list[ProviderConfig]:
        with self._lock:
            raw = self._store.search(self._PREFIX)
        return [
            self._from_raw(k[len(self._PREFIX):], v) for k, v in sorted(raw.items())
        ]

    def get(self, name: str) -> ProviderConfig | None:
        with self._lock:
            raw = self._store.get(f"{self._PREFIX}{name}")
        return self._from_raw(name, raw) if raw is not None else None

    def create(self, data: dict[str, Any]) -> ProviderConfig:
        config = ProviderConfig.from_dict(data)
        with self._lock:
            if self._store.get(f"{self._PREFIX}{config.name}") is not None:
                raise ValidationError(f"provider '{config.name}' already exists")
            self._store.set(f"{self._PREFIX}{config.name}", config.__dict__)
        return config

    def update(self, name: str, data: dict[str, Any]) -> ProviderConfig:
        with self._lock:
            existing = self._store.get(f"{self._PREFIX}{name}")
            if existing is None:
                raise NotFoundError(f"provider '{name}' not found")
            merged = dict(existing)
            merged.update({k: v for k, v in data.items() if k not in ("name", "type")})
            merged["name"] = name
            config = ProviderConfig.from_dict(merged)
            self._store.set(f"{self._PREFIX}{name}", config.__dict__)
        return config

    def delete(self, name: str) -> None:
        with self._lock:
            if not self._store.delete(f"{self._PREFIX}{name}"):
                raise NotFoundError(f"provider '{name}' not found")

    @staticmethod
    def _from_raw(name: str, raw: dict[str, Any]) -> ProviderConfig:
        data = dict(raw)
        data["name"] = name
        return ProviderConfig.from_dict(data)


class AssistantRegistry:
    """CRUD over assistant profiles, persisted in local JSON."""

    _PREFIX = "assistant::"

    def __init__(self, store: JsonStore, providers: ProviderRegistry) -> None:
        self._store = store
        self._providers = providers
        self._lock = threading.RLock()

    def list(self, include_disabled: bool = True) -> list[Assistant]:
        with self._lock:
            raw = self._store.search(self._PREFIX)
        assistants = [
            self._from_raw(k[len(self._PREFIX):], v) for k, v in sorted(raw.items())
        ]
        if include_disabled:
            return assistants
        return [a for a in assistants if a.enabled]

    def get(self, assistant_id: str) -> Assistant | None:
        with self._lock:
            raw = self._store.get(f"{self._PREFIX}{assistant_id}")
        return self._from_raw(assistant_id, raw) if raw is not None else None

    def create(self, data: dict[str, Any]) -> Assistant:
        assistant = Assistant.from_dict(data)
        self._validate_references(assistant)
        with self._lock:
            if self._store.get(f"{self._PREFIX}{assistant.id}") is not None:
                raise ValidationError(f"assistant '{assistant.id}' already exists")
            self._store.set(f"{self._PREFIX}{assistant.id}", assistant.to_dict())
        return assistant

    def update(self, assistant_id: str, data: dict[str, Any]) -> Assistant:
        with self._lock:
            existing = self._store.get(f"{self._PREFIX}{assistant_id}")
            if existing is None:
                raise NotFoundError(f"assistant '{assistant_id}' not found")
            merged = dict(existing)
            merged.update(data)
            merged["id"] = assistant_id
            assistant = Assistant.from_dict(merged)
            self._validate_references(assistant)
            assistant.updated_at = __import__("time").time()
            self._store.set(f"{self._PREFIX}{assistant_id}", assistant.to_dict())
        return assistant

    def delete(self, assistant_id: str) -> None:
        with self._lock:
            if not self._store.delete(f"{self._PREFIX}{assistant_id}"):
                raise NotFoundError(f"assistant '{assistant_id}' not found")

    def set_enabled(self, assistant_id: str, enabled: bool) -> Assistant:
        return self.update(assistant_id, {"enabled": enabled})

    def list_capabilities(self) -> list[str]:
        seen: set[str] = set()
        for assistant in self.list(include_disabled=False):
            seen.update(c.lower() for c in assistant.capabilities)
        return sorted(seen)

    def find_by_capabilities(self, required: list[str], any_of: bool = False, include_disabled: bool = False) -> list[Assistant]:
        matches = []
        for assistant in self.list(include_disabled=include_disabled):
            if assistant.matches_capabilities(required, any_of=any_of):
                matches.append(assistant)
        return matches

    def _validate_references(self, assistant: Assistant) -> None:
        if self._providers.get(assistant.provider) is None:
            raise ValidationError(
                f"assistant references unknown provider '{assistant.provider}'; "
                f"known: {[p.name for p in self._providers.list()]}"
            )

    @staticmethod
    def _from_raw(assistant_id: str, raw: dict[str, Any]) -> Assistant:
        data = dict(raw)
        data["id"] = assistant_id
        return Assistant.from_dict(data)


def build_registries(store_base: JsonStore | None = None) -> tuple[ProviderRegistry, AssistantRegistry]:
    """Build registries on top of the standard local stores."""
    from blackbox.core.storage import get_store

    providers = ProviderRegistry(get_store("providers"))
    assistants = AssistantRegistry(get_store("assistants"), providers)
    return providers, assistants
