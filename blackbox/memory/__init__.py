"""Memory subsystem: models, manager, and MCP tools.

Provides categorized, searchable memory with tags and project scoping.
"""

from blackbox.memory.manager import MemoryManager, build_memory_manager
from blackbox.memory.models import (
    MemoryCategory,
    MemoryEntry,
    MemoryError,
    NotFoundError,
    ValidationError,
    json_response,
    memory_index_key,
    memory_key,
)

__all__ = [
    "MemoryCategory",
    "MemoryEntry",
    "MemoryError",
    "MemoryManager",
    "NotFoundError",
    "ValidationError",
    "build_memory_manager",
    "json_response",
    "memory_index_key",
    "memory_key",
]
