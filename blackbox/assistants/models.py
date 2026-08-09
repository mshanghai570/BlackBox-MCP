"""Assistant models: ProviderConfig, Assistant, Task, and exceptions."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Literal

TaskStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
DelegationMode = Literal["delegate", "parallel", "review", "debate", "pipeline"]
MemoryCategory = Literal["project_facts", "architectural_decisions", "discoveries", "bugs", "failed_approaches", "recommendations", "agent_observations", "user_instructions"]


class AssistantError(Exception):
    """Base error for assistant system failures (maps to a structured JSON error)."""


class NotFoundError(AssistantError):
    """Requested assistant/provider/task does not exist."""


class ValidationError(AssistantError):
    """Configuration failed validation."""


class TaskError(AssistantError):
    """Task could not be created or executed."""


_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]*$")


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", value.strip().lower()).strip("_") or "assistant"
    return slug[:48]


def _safe_float(value: Any, name: str) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be a number, got {value!r}")
    if not (0.0 <= num <= 2.0):
        raise ValidationError(f"{name} must be between 0.0 and 2.0")
    return num


def _safe_int(value: Any, name: str, minimum: int) -> int | None:
    if value is None:
        return None
    try:
        num = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be an integer, got {value!r}")
    if num < minimum:
        raise ValidationError(f"{name} must be >= {minimum}")
    return num


def _validate_identifier(value: str, name: str) -> str:
    if not value or not value.strip():
        raise ValidationError(f"{name} must not be empty")
    value = value.strip()
    if not _ID_RE.match(value):
        raise ValidationError(
            f"{name} must match ^[a-z0-9][a-z0-9_-]*$ (lowercase letters, digits, '-' or '_')"
        )
    return value


@dataclass
class ProviderConfig:
    """How to reach an AI provider. API keys are referenced by env-var name only."""

    name: str
    type: str
    endpoint: str = ""
    api_key_env: str = ""
    options: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProviderConfig":
        name = _validate_identifier(str(data.get("name", "")), "provider name")
        ptype = str(data.get("type", "")).strip()
        if not ptype:
            raise ValidationError("provider type must not be empty")
        endpoint = str(data.get("endpoint", "")).strip()
        api_key_env = str(data.get("api_key_env", "")).strip()
        options = data.get("options") or {}
        if not isinstance(options, dict):
            raise ValidationError("provider options must be an object")
        return cls(name=name, type=ptype, endpoint=endpoint, api_key_env=api_key_env, options=options)

    def public_dict(self) -> dict[str, Any]:
        """Config safe to return to MCP clients: never the key value, only its env-var name."""
        return {
            "name": self.name,
            "type": self.type,
            "endpoint": self.endpoint,
            "api_key_env": self.api_key_env or None,
            "has_api_key_env": bool(self.api_key_env),
            "options": {k: v for k, v in self.options.items() if k != "api_key"},
        }

    def resolve_api_key(self) -> str | None:
        if not self.api_key_env:
            return None
        return _resolve_secret(self.api_key_env)


_env_cache: dict[str, str] | None = None


def _load_env_file() -> dict[str, str]:
    """Load KEY=VALUE pairs from ~/.blackbox/.env once (local secret store)."""
    global _env_cache
    if _env_cache is not None:
        return _env_cache
    values: dict[str, str] = {}
    try:
        from pathlib import Path

        env_file = Path.home() / ".blackbox" / ".env"
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    except OSError:
        pass
    _env_cache = values
    return values


def _resolve_secret(env_var: str) -> str | None:
    """Resolve a secret: process environment first, then the local .env file."""
    import os

    value = os.environ.get(env_var)
    if value:
        return value
    return _load_env_file().get(env_var) or None


@dataclass
class Assistant:
    """A user-defined, provider/model-agnostic agent profile."""

    id: str
    name: str
    description: str = ""
    role: str = ""
    provider: str = ""
    model: str = ""
    system_prompt: str = ""
    temperature: float | None = None
    max_tokens: int | None = None
    enabled: bool = True
    capabilities: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    filesystem_permissions: list[str] = field(default_factory=list)
    command_execution_permissions: list[str] = field(default_factory=list)
    max_delegation_depth: int = 3
    timeout: float = 600.0
    memory_access: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Assistant":
        ident = str(data.get("id", "")).strip() or _slugify(str(data.get("name", "")))
        ident = _validate_identifier(ident, "assistant id")
        name = str(data.get("name", "")).strip()
        if not name:
            raise ValidationError("assistant name must not be empty")
        provider = str(data.get("provider", "")).strip()
        model = str(data.get("model", "")).strip()
        if not provider:
            raise ValidationError("assistant provider must not be empty")
        if not model:
            raise ValidationError("assistant model must not be empty")

        def _str_list(value: Any, name: str) -> list[str]:
            if value is None:
                return []
            if not isinstance(value, list):
                raise ValidationError(f"{name} must be a list of strings")
            items = [str(x).strip() for x in value if str(x).strip()]
            return list(dict.fromkeys(items))

        def _safe_int_opt(value: Any, name: str, minimum: int, default: int) -> int:
            if value is None:
                return default
            try:
                num = int(value)
            except (TypeError, ValueError):
                raise ValidationError(f"{name} must be an integer, got {value!r}")
            if num < minimum:
                raise ValidationError(f"{name} must be >= {minimum}")
            return num

        def _safe_float_opt(value: Any, name: str, minimum: float, maximum: float, default: float) -> float:
            if value is None:
                return default
            try:
                num = float(value)
            except (TypeError, ValueError):
                raise ValidationError(f"{name} must be a number, got {value!r}")
            if not (minimum <= num <= maximum):
                raise ValidationError(f"{name} must be between {minimum} and {maximum}")
            return num

        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict):
            raise ValidationError("assistant metadata must be an object")

        return cls(
            id=ident,
            name=name,
            description=str(data.get("description", "")).strip(),
            role=str(data.get("role", "")).strip(),
            provider=provider,
            model=model,
            system_prompt=str(data.get("system_prompt", "")).strip(),
            temperature=_safe_float(data.get("temperature"), "temperature"),
            max_tokens=_safe_int(data.get("max_tokens"), "max_tokens", minimum=1),
            enabled=bool(data.get("enabled", True)),
            capabilities=_str_list(data.get("capabilities"), "capabilities"),
            permissions=_str_list(data.get("permissions"), "permissions"),
            filesystem_permissions=_str_list(data.get("filesystem_permissions"), "filesystem_permissions"),
            command_execution_permissions=_str_list(data.get("command_execution_permissions"), "command_execution_permissions"),
            max_delegation_depth=_safe_int_opt(data.get("max_delegation_depth"), "max_delegation_depth", 0, 3),
            timeout=_safe_float_opt(data.get("timeout"), "timeout", 1.0, 3600.0, 600.0),
            memory_access=_str_list(data.get("memory_access"), "memory_access"),
            metadata=dict(metadata),
            created_at=float(data.get("created_at", time.time())),
            updated_at=float(data.get("updated_at", time.time())),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "role": self.role,
            "provider": self.provider,
            "model": self.model,
            "system_prompt": self.system_prompt,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "enabled": self.enabled,
            "capabilities": self.capabilities,
            "permissions": self.permissions,
            "filesystem_permissions": self.filesystem_permissions,
            "command_execution_permissions": self.command_execution_permissions,
            "max_delegation_depth": self.max_delegation_depth,
            "timeout": self.timeout,
            "memory_access": self.memory_access,
            "metadata": self.metadata,
        }

    def matches_capabilities(self, required: list[str], any_of: bool = False) -> bool:
        want = {c.lower() for c in required if c.strip()}
        if not want:
            return True
        have = {c.lower() for c in self.capabilities}
        if any_of:
            return bool(want & have)
        return want.issubset(have)


@dataclass
class Task:
    """A delegated task with persistent identity and lifecycle metadata."""

    task_id: str
    assistant_id: str
    status: TaskStatus = "queued"
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    completed_at: float | None = None
    task: str = ""
    context: dict[str, Any] = field(default_factory=dict)
    result: str | None = None
    error: str | None = None
    timeout: float | None = None
    depth: int = 0
    mode: DelegationMode = "delegate"
    files_inspected: list[str] = field(default_factory=list)
    files_modified: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    duration_ms: int = 0

    @classmethod
    def new(cls, assistant_id: str, task: str, context: dict[str, Any], timeout: float | None, depth: int, mode: DelegationMode = "delegate") -> "Task":
        return cls(
            task_id=uuid.uuid4().hex[:16],
            assistant_id=assistant_id,
            task=task,
            context=context,
            timeout=timeout,
            depth=depth,
            mode=mode,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in known})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def public_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "assistant_id": self.assistant_id,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "task": self.task,
            "context": self.context,
            "result": self.result,
            "error": self.error,
            "timeout": self.timeout,
            "depth": self.depth,
            "mode": self.mode,
            "files_inspected": self.files_inspected,
            "files_modified": self.files_modified,
            "recommendations": self.recommendations,
            "duration_ms": self.duration_ms,
        }


def json_response(payload: Any) -> str:
    """Serialize an agent-friendly JSON response."""
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)
