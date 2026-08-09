"""agent_handoff — leave and pick up notes for other agents/contexts."""

import json
import time
import uuid
from typing import Literal

from blackbox import mcp
from blackbox.core.storage import get_store


@mcp.tool()
def agent_handoff(
    action: Literal["write", "read", "resolve"],
    to: str,
    message: str = "",
    from_agent: str = "default",
    note_id: str = "",
) -> str:
    """Write, read, or resolve handoff notes between agents.

    Notes persist locally (JSON) until resolved.

    Args:
        action: write (leave a note), read (fetch open notes addressed to `to`),
            or resolve (close a note by id).
        to: Recipient — an agent or context name (e.g. "frontend-agent").
        message: Note body (required for write).
        from_agent: Name of the agent leaving the note (default "default").
        note_id: Note id (required for resolve).

    Returns:
        JSON result.
    """
    store = get_store("handoffs")

    if action == "write":
        if not message:
            return json.dumps({"error": "message is required for 'write'"})
        note_id = uuid.uuid4().hex[:12]
        note = {
            "id": note_id,
            "to": to,
            "from": from_agent,
            "message": message,
            "status": "open",
            "created_at": time.time(),
        }
        store.set(f"note::{note_id}", note)
        return json.dumps({"ok": True, "id": note_id, "to": to})

    if action == "read":
        notes = [
            note
            for key, note in store.search("note::").items()
            if note.get("to") == to and note.get("status") == "open"
        ]
        notes.sort(key=lambda n: n.get("created_at", 0))
        return json.dumps({"ok": True, "to": to, "notes": notes})

    if action == "resolve":
        note = store.get(f"note::{note_id}")
        if note is None:
            return json.dumps({"error": f"no note with id {note_id}"})
        note["status"] = "resolved"
        note["resolved_at"] = time.time()
        store.set(f"note::{note_id}", note)
        return json.dumps({"ok": True, "id": note_id})

    return json.dumps({"error": f"unknown action: {action}"})
