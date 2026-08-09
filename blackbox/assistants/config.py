"""Configuration loader for providers and assistants."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from blackbox.assistants.models import Assistant, ProviderConfig, ValidationError
from blackbox.assistants.registry import AssistantRegistry, ProviderRegistry


def load_config(path: str | Path) -> tuple[ProviderRegistry, AssistantRegistry]:
    """Load providers and assistants from a JSON config file."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with open(path) as f:
        data = json.load(f)

    providers = ProviderRegistry()
    assistants = AssistantRegistry(providers=providers)

    for p in data.get("providers", []):
        config = providers.create(p)

    for a in data.get("assistants", []):
        assistants.create(a)

    return providers, assistants


def find_config() -> Path | None:
    """Find config file in standard locations."""
    candidates = [
        Path.cwd() / "blackbox_config.json",
        Path.home() / ".blackbox" / "config.json",
        Path.cwd() / "blackbox_config.yaml",
        Path.home() / ".blackbox" / "config.yaml",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def load_default_config() -> tuple[ProviderRegistry, AssistantRegistry]:
    """Load config from default location or return empty registries."""
    config_path = find_config()
    if config_path:
        return load_config(config_path)
    from blackbox.core.storage import JsonStore
    from pathlib import Path
    store = JsonStore(Path('.tmp_config') / 'providers.json')
    providers = ProviderRegistry(store)
    assistants = AssistantRegistry(store, providers=providers)
    return providers, assistants
