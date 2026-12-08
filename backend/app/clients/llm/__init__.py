"""LLM access behind one interface. Pick the provider with LLM_PROVIDER (ollama | openai); see core/config.py.

The agent calls `chat`, `stream_chat` and `ready`; nothing outside this package knows which provider runs.
"""
from __future__ import annotations

from functools import lru_cache

from ...core.config import Settings, settings
from .base import ChatResult, LLMError, Provider, Usage
from .ollama import OllamaProvider
from .openai_compat import OpenAICompatProvider

__all__ = ["ChatResult", "LLMError", "Provider", "Usage", "build_provider", "chat", "provider", "ready", "stream_chat"]


def build_provider(s: Settings) -> Provider:
    if s.llm_provider == "openai":
        key = s.llm_api_key.get_secret_value() if s.llm_api_key else None
        return OpenAICompatProvider(s.llm_url, s.llm_model_name, key, s.llm_timeout_s, s.llm_max_retries,
                                    s.llm_retry_max_wait_s)
    return OllamaProvider(s.llm_url, s.llm_model_name, s.llm_timeout_s)


@lru_cache
def provider() -> Provider:
    return build_provider(settings)


async def chat(messages: list[dict], usage: Usage, tools: list[dict] | None = None, json_schema: dict | None = None,
               max_tokens: int | None = None) -> ChatResult:
    return await provider().chat(messages, usage, tools=tools, json_schema=json_schema,
                                 max_tokens=max_tokens or settings.llm_max_tokens_plan)


def stream_chat(messages: list[dict], usage: Usage):
    return provider().stream_chat(messages, usage, max_tokens=settings.llm_max_tokens_summary)


async def ready() -> tuple[bool, str]:
    return await provider().ready()
