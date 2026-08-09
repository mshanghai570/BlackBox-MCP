"""Local, file-backed JSON storage shared by all BlackBox tools."""

import json
import os
import threading
from pathlib import Path

DEFAULT_DIR = Path.home() / ".blackbox"


class JsonStore:
    """A tiny thread-safe JSON file store (read-modify-write)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write({})

    def _read(self) -> dict:
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write(self, data: dict) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)

    def get(self, key: str, default=None):
        with self._lock:
            return self._read().get(key, default)

    def set(self, key: str, value) -> None:
        with self._lock:
            data = self._read()
            data[key] = value
            self._write(data)

    def delete(self, key: str) -> bool:
        with self._lock:
            data = self._read()
            if key in data:
                del data[key]
                self._write(data)
                return True
            return False

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._read())

    def search(self, prefix: str) -> dict:
        with self._lock:
            data = self._read()
            return {key: val for key, val in data.items() if key.startswith(prefix)}


_stores: dict[str, JsonStore] = {}


def get_store(name: str) -> JsonStore:
    """Return a shared store persisted to ~/.blackbox/<name>.json."""
    if name not in _stores:
        _stores[name] = JsonStore(DEFAULT_DIR / f"{name}.json")
    return _stores[name]
