"""Configurable Agent Assistants subsystem.

Exposes the assistant/provider registries and the task manager as a
single, easy-to-import surface for the MCP tools layer.
"""

from blackbox.assistants.models import (
    Assistant,
    AssistantError,
    NotFoundError,
    ProviderConfig,
    Task,
    TaskError,
    ValidationError,
    json_response,
)
from blackbox.assistants.providers import PROVIDER_TYPES, build_provider
from blackbox.assistants.registry import AssistantRegistry, ProviderRegistry, build_registries
from blackbox.assistants.tasks import TaskManager, build_task_manager

__all__ = [
    "Assistant",
    "AssistantError",
    "AssistantRegistry",
    "NotFoundError",
    "PROVIDER_TYPES",
    "ProviderConfig",
    "ProviderRegistry",
    "Task",
    "TaskError",
    "TaskManager",
    "ValidationError",
    "build_provider",
    "build_registries",
    "build_task_manager",
    "json_response",
]
