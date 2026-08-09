"""Memory models: MemoryEntry and exceptions for categorized memory."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal


class MemoryError(Exception):
    """Base error for memory system failures."""


class NotFoundError(MemoryError):
    """Requested memory entry does not exist."""


class ValidationError(MemoryError):
    """Memory entry failed validation."""


MemoryCategory = Literal[
    "project_facts",
    "architectural_decisions",
    "discoveries",
    "bugs",
    "failed_approaches",
    "recommendations",
    "agent_observations",
    "user_instructions",
]


@dataclass
class MemoryEntry:
    """A categorized memory entry with optional tags and metadata."""

    entry_id: str
    category: str
    project: str = ""
    key: str = ""
    value: Any = None
    tags: list[str] = field(default_factory=list)
    source_agent: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    @classmethod
    def new(
        cls,
        category: str,
        value: Any,
        project: str = "",
        key: str = "",
        tags: list[str] | None = None,
        source_agent: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> MemoryEntry:
        return cls(
            entry_id=uuid.uuid4().hex[:16],
            category=category,
            project=project,
            key=key,
            value=value,
            tags=tags or [],
            source_agent=source_agent,
            metadata=metadata or {},
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MemoryEntry:
        known = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in known})

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "category": self.category,
            "project": self.project,
            "key": self.key,
            "value": self.value,
            "tags": self.tags,
            "source_agent": self.source_agent,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def public_dict(self) -> dict[str, Any]:
        return self.to_dict()


def json_response(payload: Any) -> str:
    """Serialize an agent-friendly JSON response."""
    import json
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def memory_key(entry_id: str) -> str:
    return f"memory::{entry_id}"


def memory_index_key(project: str, category: str) -> str:
    return f"memory_index::{project}::{category}"
