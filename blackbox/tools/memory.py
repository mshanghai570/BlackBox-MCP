"""MCP tools: categorized memory management.

Registers on the shared FastMCP instance. All tools return structured JSON.
"""

from __future__ import annotations

import json
from typing import Any

from blackbox import mcp

from blackbox.memory.manager import build_memory_manager
from blackbox.memory.models import MemoryError, NotFoundError, ValidationError, json_response

_memory = build_memory_manager()


# ---------------------------------------------------------------------------
# Memory CRUD
# ---------------------------------------------------------------------------


@mcp.tool()
def save_memory(
    category: str,
    value: str,
    project: str = "",
    key: str = "",
    tags: str = "[]",
    source_agent: str = "",
    metadata: str = "{}",
) -> str:
    """Write a categorized memory entry.

    Memory is intentionally structured and explicit — BlackBox does not
    automatically store everything.

    Args:
        category: Memory category (project_facts, architectural_decisions,
            discoveries, bugs, failed_approaches, recommendations,
            agent_observations, user_instructions).
        value: JSON-serializable value to store.
        project: Optional project scope (e.g. absolute path).
        key: Optional human-readable key.
        tags: JSON list of tags for search/filtering.
        source_agent: Optional agent id that wrote this entry.
        metadata: JSON object of additional metadata.

    Returns:
        JSON: {"ok": true, "entry": {...}}
    """
    try:
        parsed_value = _parse_json(value)
        entry = _memory.write(
            category=category,
            value=parsed_value,
            project=project,
            key=key,
            tags=_json_list(tags, "tags"),
            source_agent=source_agent,
            metadata=_json_dict(metadata, "metadata"),
        )
        return json_response({"ok": True, "entry": entry.public_dict()})
    except (MemoryError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def get_memory(entry_id: str) -> str:
    """Retrieve a memory entry by id.

    Args:
        entry_id: Memory entry id.

    Returns:
        JSON: {"ok": true, "entry": {...}} or not found.
    """
    entry = _memory.get(entry_id)
    if entry is None:
        return json_response({"ok": False, "error": f"memory entry '{entry_id}' not found"})
    return json_response({"ok": True, "entry": entry.public_dict()})


@mcp.tool()
def search_memory(
    project: str = "",
    category: str = "",
    tags: str = "[]",
    query: str = "",
    limit: int = 50,
) -> str:
    """Search memory by project, category, tags, or free text.

    Args:
        project: Optional project scope.
        category: Optional category filter.
        tags: JSON list of required tags (all must match).
        query: Free text search across key/value/tags/metadata.
        limit: Maximum results (default 50).

    Returns:
        JSON: {"ok": true, "entries": [...]}
    """
    try:
        entries = _memory.search(
            project=project,
            category=category,
            tags=_json_list(tags, "tags") if tags else [],
            query=query,
            limit=limit,
        )
        return json_response({"ok": True, "count": len(entries), "entries": [e.public_dict() for e in entries]})
    except (MemoryError, ValueError, json.JSONDecodeError) as exc:
        return json_response({"ok": False, "error": str(exc)})


@mcp.tool()
def delete_memory(entry_id: str) -> str:
    """Delete a memory entry by id.

    Args:
        entry_id: Memory entry id.

    Returns:
        JSON result.
    """
    if _memory.delete(entry_id):
        return json_response({"ok": True, "deleted": entry_id})
    return json_response({"ok": False, "error": f"memory entry '{entry_id}' not found"})


@mcp.tool()
def list_memory_categories(project: str = "") -> str:
    """List all memory categories in use (optionally scoped to a project).

    Args:
        project: Optional project filter.

    Returns:
        JSON: {"ok": true, "categories": [...]}
    """
    categories = _memory.list_categories(project=project)
    return json_response({"ok": True, "categories": categories})




@mcp.tool()
def cleanup_memory(max_age_days: int = 90, max_entries: int = 10000) -> str:
    """Clean up old memory entries based on retention policy.

    Args:
        max_age_days: Maximum age in days (default 90).
        max_entries: Maximum number of entries to keep (default 10000).

    Returns:
        JSON: {"ok": true, "cleanup": {...}}
    """
    from blackbox.memory.manager import build_memory_manager
    memory = build_memory_manager()
    memory._max_entry_age_days = max_age_days
    memory._max_entries = max_entries
    result = memory.cleanup()
    return json_response({'ok': True, 'cleanup': result})

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _json_list(value: str, name: str) -> list[str]:
    import json

    if isinstance(value, list):
        parsed = value
    else:
        parsed = json.loads(value or "[]")
    if not isinstance(parsed, list):
        raise ValidationError(f"{name} must be a JSON list")
    items = [str(x).strip() for x in parsed if str(x).strip()]
    return list(dict.fromkeys(items))


def _json_dict(value: str, name: str) -> dict[str, Any]:
    import json

    if isinstance(value, dict):
        parsed = value
    else:
        parsed = json.loads(value or "{}")
    if not isinstance(parsed, dict):
        raise ValidationError(f"{name} must be a JSON object")
    return parsed


def _parse_json(value: Any):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value
