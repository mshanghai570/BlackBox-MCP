"""Provider abstraction: how an AI model is reached."""

from __future__ import annotations

import abc
from typing import Any

from blackbox.assistants.models import ProviderConfig


class Provider(abc.ABC):
    """Interface implemented by every provider adapter."""

    type: str = "base"

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @abc.abstractmethod
    async def complete(self, system_prompt: str, user_prompt: str, temperature: float | None = None, max_tokens: int | None = None) -> str:
        """Return the model's text response for the given prompts."""


class StubProvider(Provider):
    """Offline provider used for tests and local experimentation.

    Returns a deterministic echo so the delegation pipeline can be exercised
    without any network access.
    """

    type = "stub"

    async def complete(self, system_prompt: str, user_prompt: str, temperature: float | None = None, max_tokens: int | None = None) -> str:
        import asyncio

        delay = float(self.config.options.get("delay", 0))
        if delay > 0:
            await asyncio.sleep(delay)
        reply = self.config.options.get("reply", "[stub response]")
        return f"{reply} | system={system_prompt[:80]!r} user={user_prompt[:200]!r}"


class OpenAiCompatibleProvider(Provider):
    """Any OpenAI-compatible /chat/completions endpoint (Mistral, OpenRouter, Gemini, ...)."""

    type = "openai_compatible"

    async def complete(self, system_prompt: str, user_prompt: str, temperature: float | None = None, max_tokens: int | None = None) -> str:
        import httpx

        endpoint = (self.config.endpoint or self.config.options.get("endpoint") or "").rstrip("/")
        if not endpoint:
            raise ValueError(f"provider '{self.config.name}' is missing an endpoint")
        api_key = self.config.resolve_api_key()
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload: dict[str, Any] = {
            "model": self.config.options.get("model", ""),
            "messages": [
                {"role": "system", "content": system_prompt or "You are a helpful assistant."},
                {"role": "user", "content": user_prompt},
            ],
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        timeout = float(self.config.options.get("timeout", 120))
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{endpoint}/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ValueError(f"unexpected response shape from {self.config.name}: {data!r:.200}")


class OllamaProvider(Provider):
    """Ollama local (or cloud) /api/chat endpoint."""

    type = "ollama"

    async def complete(self, system_prompt: str, user_prompt: str, temperature: float | None = None, max_tokens: int | None = None) -> str:
        import httpx

        endpoint = (self.config.endpoint or self.config.options.get("endpoint") or "http://localhost:11434").rstrip("/")
        api_key = self.config.resolve_api_key()
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload: dict[str, Any] = {
            "model": self.config.options.get("model", ""),
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt or "You are a helpful assistant."},
                {"role": "user", "content": user_prompt},
            ],
        }
        if temperature is not None:
            payload["options"] = {"temperature": temperature}
        timeout = float(self.config.options.get("timeout", 120))
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{endpoint}/api/chat", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        return str(data.get("message", {}).get("content", ""))




class MistralProvider(Provider):
    type = "mistral"
    async def complete(self, system_prompt: str, user_prompt: str, temperature: float | None = None, max_tokens: int | None = None) -> str:
        import httpx
        endpoint = (self.config.endpoint or self.config.options.get("endpoint") or "https://api.mistral.ai/v1").rstrip("/")
        api_key = self.config.resolve_api_key()
        if not api_key:
            raise ValueError("provider '%s' requires an API key" % self.config.name)
        headers = {"Content-Type": "application/json", "Authorization": "Bearer %s" % api_key}
        payload = {"model": self.config.options.get("model", "mistral-tiny"), "messages": [{"role": "system", "content": system_prompt or "You are a helpful assistant."}, {"role": "user", "content": user_prompt}]}
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        timeout = float(self.config.options.get("timeout", 120))
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post("%s/chat/completions" % endpoint, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ValueError("unexpected response shape from %s: %r" % (self.config.name, data[:200]))

class StepFunProvider(Provider):
    type = "stepfun"
    async def complete(self, system_prompt: str, user_prompt: str, temperature: float | None = None, max_tokens: int | None = None) -> str:
        import httpx
        endpoint = (self.config.endpoint or self.config.options.get("endpoint") or "https://api.stepfun.com/v1").rstrip("/")
        api_key = self.config.resolve_api_key()
        if not api_key:
            raise ValueError("provider '%s' requires an API key" % self.config.name)
        headers = {"Content-Type": "application/json", "Authorization": "Bearer %s" % api_key}
        payload = {"model": self.config.options.get("model", "step-2-16k"), "messages": [{"role": "system", "content": system_prompt or "You are a helpful assistant."}, {"role": "user", "content": user_prompt}]}
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        timeout = float(self.config.options.get("timeout", 120))
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post("%s/chat/completions" % endpoint, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ValueError("unexpected response shape from %s: %r" % (self.config.name, data[:200]))

PROVIDER_TYPES: dict[str, type[Provider]] = {
    "stub": StubProvider,
    "openai_compatible": OpenAiCompatibleProvider,
    "ollama": OllamaProvider,
    "mistral": MistralProvider,
    "stepfun": StepFunProvider,
}


def build_provider(config: ProviderConfig) -> Provider:
    """Instantiate a provider adapter from its config; raises KeyError for unknown types."""
    try:
        cls = PROVIDER_TYPES[config.type]
    except KeyError:
        raise ValueError(f"unknown provider type '{config.type}' (known: {sorted(PROVIDER_TYPES)})")
    return cls(config)
