"""Provider-neutral LLM types. The agent only ever sees these; providers translate to/from their wire format."""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol


class LLMError(Exception):
    """A model call failed. `code` is shown to the user and drives the UI message.

    llm_unavailable (unreachable / 5xx) · llm_auth (bad or missing key) · llm_rate_limited (quota after retries) ·
    llm_timeout · llm_bad_request (the provider rejected the request, e.g. model without tool support).
    """

    def __init__(self, message: str, code: str = "llm_unavailable"):
        super().__init__(message)
        self.code = code


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0

    def add(self, prompt: int | None, completion: int | None) -> None:
        self.prompt_tokens += prompt or 0
        self.completion_tokens += completion or 0
        self.calls += 1


@dataclass
class ChatResult:
    content: str
    tool_calls: list[dict] = field(default_factory=list)  # [{"name", "arguments": dict}]


class Provider(Protocol):
    """Messages use one neutral shape: {"role", "content"}, assistant {"tool_calls": [{"function": {"name",
    "arguments": dict}}]}, tool {"role": "tool", "content", "tool_name"}."""
    name: str
    model: str

    async def chat(self, messages: list[dict], usage: Usage, tools: list[dict] | None = None,
                   json_schema: dict | None = None, max_tokens: int = 512) -> ChatResult: ...

    def stream_chat(self, messages: list[dict], usage: Usage, max_tokens: int = 400) -> AsyncIterator[str]: ...

    async def ready(self) -> tuple[bool, str]: ...  # (usable, detail)
