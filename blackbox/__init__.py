"""BlackBox — minimal FastMCP server with local-only storage."""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "BlackBox",
    instructions=(
        "BlackBox provides lightweight, local context tools (project_scan, "
        "project_memory, agent_handoff) plus a configurable Agent Assistants "
        "system: assistants, providers, capability discovery, and async task "
        "delegation. All data is stored locally under ~/.blackbox/."
    ),
    log_level="ERROR",
)

# Auto-load configuration from standard locations
from blackbox.assistants.config import load_default_config  # noqa: E402,F401
from blackbox.assistants.registry import AssistantRegistry, ProviderRegistry  # noqa: E402,F401
from blackbox.assistants.tasks import build_task_manager  # noqa: E402,F401

_providers, _assistants = load_default_config()
_tasks = build_task_manager(assistants=_assistants, providers=_providers)

from blackbox.tools import agents, assistants, memory, project, status  # noqa: E402,F401

__all__ = ["mcp"]
