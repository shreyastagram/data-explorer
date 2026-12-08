"""External dependencies of the agent, injected so the loop is testable without monkeypatching."""
from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from ..clients.llm import ChatResult, Usage


class ChatFn(Protocol):
    def __call__(self, messages: list[dict], usage: Usage, tools: list[dict] | None = None,
                 json_schema: dict | None = None, max_tokens: int | None = None) -> Awaitable[ChatResult]: ...


@dataclass(frozen=True)
class AgentDeps:
    chat: ChatFn  # one tool-calling decision
    stream_chat: Callable[[list[dict], Usage], AsyncIterator[str]]  # streamed summary
    run_query: Callable[[str], tuple[list[str], list[list]]]  # guardrail-approved SQL → (columns, rows)

    @classmethod
    def default(cls) -> AgentDeps:
        from ..clients.clickhouse import run_readonly
        from ..clients.llm import chat, stream_chat
        return cls(chat=chat, stream_chat=stream_chat, run_query=run_readonly)
