"""Memory manager — categorized, searchable memory with tags and project scoping.

Provides:
- write/read/delete memory entries by category
- search by project, tags, category, or free text
- list categories and recent entries
"""

from __future__ import annotations

import re
import threading
from typing import Any

from blackbox.memory.models import MemoryEntry, MemoryError, NotFoundError, ValidationError, memory_index_key, memory_key


class MemoryManager:
    """High-level API for categorized memory operations."""

    def __init__(self, store, max_entry_age_days: int = 90, max_entries: int = 10000) -> None:
        self._store = store
        self._lock = threading.RLock()
        self._max_entry_age_days = max_entry_age_days
        self._max_entries = max_entries
        self._cleanup_interval_hours = 24
        self._last_cleanup = 0
        self._cleanup_thread = None
        self._cleanup_stop = threading.Event()



    def auto_cleanup(self) -> dict:
        import time
        now = time.time()
        hours_since_last = (now - self._last_cleanup) / 3600
        if hours_since_last < self._cleanup_interval_hours:
            return {'skipped': True, 'hours_since_last': round(hours_since_last, 2)}
        self._last_cleanup = now
        return self.cleanup()

    def set_cleanup_interval(self, hours: int) -> None:
        self._cleanup_interval_hours = max(1, hours)


    def start_background_cleanup(self) -> None:
        import time
        def _cleanup_loop():
            while not self._cleanup_stop.wait(self._cleanup_interval_hours * 3600):
                try:
                    self.cleanup()
                except Exception:
                    pass
        self._cleanup_thread = threading.Thread(target=_cleanup_loop, daemon=True)
        self._cleanup_thread.start()

    def stop_background_cleanup(self) -> None:
        self._cleanup_stop.set()
        if self._cleanup_thread:
            self._cleanup_thread.join(timeout=5)

    def cleanup(self) -> dict:
        import time
        cutoff = time.time() - (self._max_entry_age_days * 86400)
        removed_by_age = 0
        removed_by_count = 0
        with self._lock:
            raw = self._store.search('memory::')
        entries = []
        for key, data in raw.items():
            try:
                entry = MemoryEntry.from_dict(data)
            except Exception:
                continue
            entries.append((key, entry))
        entries.sort(key=lambda x: x[1].updated_at, reverse=True)
        to_remove = set()
        for key, entry in entries:
            if entry.updated_at < cutoff:
                to_remove.add(key)
                removed_by_age += 1
        if len(entries) - len(to_remove) > self._max_entries:
            excess = len(entries) - len(to_remove) - self._max_entries
            for key, entry in entries:
                if excess <= 0:
                    break
                if key not in to_remove:
                    to_remove.add(key)
                    removed_by_count += 1
                    excess -= 1
        with self._lock:
            for key in to_remove:
                self._store.delete(key)
        return {'removed_by_age': removed_by_age, 'removed_by_count': removed_by_count, 'total_removed': len(to_remove)}

    # -- write --------------------------------------------------------------

    def write(
        self,
        category: str,
        value: Any,
        project: str = "",
        key: str = "",
        tags: list[str] | None = None,
        source_agent: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> MemoryEntry:
        category = category.strip().lower()
        if not category:
            raise ValidationError("category must not be empty")
        if not _is_json_safe(value):
            raise ValidationError("memory value must be JSON serializable")
        entry = MemoryEntry.new(
            category=category,
            value=value,
            project=project.strip(),
            key=key.strip(),
            tags=[t.strip() for t in (tags or []) if str(t).strip()],
            source_agent=source_agent.strip(),
            metadata=dict(metadata or {}),
        )
        with self._lock:
            self._store.set(memory_key(entry.entry_id), entry.to_dict())
            self._index_entry(entry)
        return entry

    # -- read ----------------------------------------------------------------

    def get(self, entry_id: str) -> MemoryEntry | None:
        with self._lock:
            raw = self._store.get(memory_key(entry_id))
        return MemoryEntry.from_dict(raw) if raw else None

    def search(
        self,
        project: str = "",
        category: str = "",
        tags: list[str] | None = None,
        query: str = "",
        limit: int = 50,
    ) -> list[MemoryEntry]:
        want_tags = {t.lower().strip() for t in (tags or []) if str(t).strip()}
        query_lower = query.strip().lower()
        results: list[MemoryEntry] = []
        with self._lock:
            raw = self._store.search("memory::")
        for key, data in raw.items():
            try:
                entry = MemoryEntry.from_dict(data)
            except Exception:
                continue
            if project and entry.project != project:
                continue
            if category and entry.category != category:
                continue
            if want_tags and not want_tags.issubset({t.lower() for t in entry.tags}):
                continue
            if query_lower and not _matches_query(entry, query_lower):
                continue
            results.append(entry)
        results.sort(key=lambda e: e.updated_at, reverse=True)
        return results[: max(1, limit)]

    def delete(self, entry_id: str) -> bool:
        entry = self.get(entry_id)
        if entry is None:
            return False
        with self._lock:
            self._store.delete(memory_key(entry_id))
            self._remove_index(entry)
        return True

    # -- categories ----------------------------------------------------------

    def list_categories(self, project: str = "") -> list[str]:
        seen: set[str] = set()
        with self._lock:
            raw = self._store.search("memory::")
        for data in raw.values():
            try:
                entry = MemoryEntry.from_dict(data)
            except Exception:
                continue
            if project and entry.project != project:
                continue
            seen.add(entry.category)
        return sorted(seen)

    # -- internals -----------------------------------------------------------

    def _index_entry(self, entry: MemoryEntry) -> None:
        idx_key = memory_index_key(entry.project or "", entry.category)
        existing = self._store.get(idx_key) or {}
        existing[entry.entry_id] = {
            "updated_at": entry.updated_at,
            "tags": entry.tags,
        }
        self._store.set(idx_key, existing)

    def _remove_index(self, entry: MemoryEntry) -> None:
        idx_key = memory_index_key(entry.project or "", entry.category)
        existing = self._store.get(idx_key) or {}
        existing.pop(entry.entry_id, None)
        if existing:
            self._store.set(idx_key, existing)
        else:
            self._store.delete(idx_key)


def _is_json_safe(value: Any) -> bool:
    import json
    try:
        json.dumps(value, ensure_ascii=False, default=str)
        return True
    except (TypeError, ValueError):
        return False


_TEXT_RE = re.compile(r"[a-z0-9_]", re.IGNORECASE)


def _matches_query(entry: MemoryEntry, query_lower: str) -> bool:
    haystack = " ".join(
        filter(None, [
            entry.category,
            entry.project,
            entry.key,
            str(entry.value),
            " ".join(entry.tags),
            entry.source_agent,
            " ".join(str(v) for v in entry.metadata.values()),
        ])
    ).lower()
    return all(part in haystack for part in query_lower.split() if part)


def build_memory_manager(store=None):
    from blackbox.core.storage import get_store
    from blackbox.memory.models import MemoryEntry
    manager = MemoryManager(store or get_store("memory_v2"))
    manager.start_background_cleanup()
    return manager
