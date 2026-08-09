"""MCP tools: blackbox_status and blackbox_help.

Registers on the shared FastMCP instance. All tools return structured JSON.
"""

from __future__ import annotations

from blackbox import mcp


@mcp.tool()
def blackbox_status() -> str:
    """Return a concise overview of BlackBox status.

    Includes:
    - number of configured assistants
    - available providers
    - available models
    - memory statistics
    - active delegations
    - delegation depth
    - available capabilities

    Does NOT expose secrets.

    Returns:
        JSON: {"ok": true, "status": {...}}
    """
    from blackbox.assistants import build_registries, build_task_manager
    from blackbox.memory.manager import build_memory_manager

    providers, assistants = build_registries()
    tasks = build_task_manager(assistants=assistants, providers=providers)
    memory = build_memory_manager()

    assistant_list = assistants.list(include_disabled=True)
    provider_list = providers.list()
    active_tasks = tasks.list(status="running") + tasks.list(status="queued")
    categories = memory.list_categories()

    status = {
        "ok": True,
        "status": {
            "assistants_count": len(assistant_list),
            "enabled_assistants_count": sum(1 for a in assistant_list if a.enabled),
            "providers_count": len(provider_list),
            "models_count": len({a.model for a in assistant_list if a.model}),
            "memory_categories_count": len(categories),
            "memory_entries_count": len(memory.search(limit=1000)),
            "active_delegations_count": len(active_tasks),
            "max_delegation_depth": getattr(tasks, "_max_depth", 3),
            "capabilities_count": len(assistants.list_capabilities()),
        },
    }
    return mcp.json_response(status)


@mcp.tool()
def blackbox_help() -> str:
    """Explain BlackBox capabilities and how an agent should use them.

    Returns a concise reference for MCP clients (including Zed) so they
    can understand what BlackBox can do without external documentation.

    Returns:
        JSON: {"ok": true, "help": {...}}
    """
    help_text = {
        "ok": True,
        "help": {
            "name": "BlackBox",
            "description": "Configurable AI agent orchestration and memory system",
            "capabilities": [
                "Configurable assistants with provider/model independence",
                "Multiple provider support (OpenAI-compatible, Ollama, Mistral, StepFun, etc.)",
                "Delegation modes: delegate, parallel, review, debate, pipeline",
                "Categorized memory with tags and project scoping",
                "Project context awareness",
                "Delegation safety limits",
                "Structured task results",
                "Observability without secrets",
            ],
            "tool_categories": {
                "assistants": [
                    "list_assistants",
                    "get_assistant",
                    "create_assistant",
                    "update_assistant",
                    "delete_assistant",
                    "enable_assistant",
                    "disable_assistant",
                ],
                "providers": [
                    "list_providers",
                    "create_provider",
                    "update_provider",
                    "delete_provider",
                ],
                "capabilities": [
                    "list_capabilities",
                    "find_assistants",
                ],
                "delegation": [
                    "delegate_task",
                    "get_task",
                    "list_tasks",
                    "cancel_task",
                ],
                "memory": [
                    "save_memory",
                    "get_memory",
                    "search_memory",
                    "delete_memory",
                    "list_memory_categories",
                ],
                "project": [
                    "project_scan",
                    "project_memory",
                ],
                "system": [
                    "blackbox_status",
                    "blackbox_help",
                ],
            },
            "workflow_example": {
                "1": "Create a provider: create_provider(name='openai', type='openai_compatible', endpoint='https://api.openai.com/v1', api_key_env='OPENAI_API_KEY')",
                "2": "Create an assistant: create_assistant(name='Pickle', provider='openai', model='gpt-4o', role='implementation', capabilities=['swift', 'ios'])",
                "3": "Delegate a task: delegate_task(assistant_id='pickle', task='Implement this feature', context={'project': '/path/to/project'})",
                "4": "Check result: get_task(task_id)",
            },
        },
    }
    return mcp.json_response(help_text)
