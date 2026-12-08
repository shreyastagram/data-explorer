"""Per-question run state, reported in the final `done` event and the question log."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..clients.llm import Usage


class Stop:
    """Why a run ended (`done.stop_reason`). The last six are hard stops that answer best-effort."""
    ANSWERED = "answered"
    CACHED = "cached"
    USER_SQL = "user_sql"
    CANNOT_ANSWER = "cannot_answer"
    REPLIED = "replied"  # answered in words (conversation or clarifying question), no SQL
    SMALL_TALK = "small_talk"
    DB_UNAVAILABLE = "db_unavailable"  # greeting/help handled without the model
    BLOCKED = "blocked"
    STEP_LIMIT = "step_limit"
    TOKEN_BUDGET = "token_budget"
    DEADLINE = "deadline"
    REPEATED_QUERY = "repeated_query"
    LLM_ERROR = "llm_error"


@dataclass
class AskState:
    usage: Usage = field(default_factory=Usage)
    outcome: str = "error"  # ok | reply | cannot_answer | blocked | invalid | error | cancelled
    cache_hit: bool = False
    sql: str | None = None
    steps: int = 0  # queries the agent attempted
    stop_reason: str = ""

    def done_event(self, latency_ms: int) -> dict:
        return {"status": self.outcome, "latency_ms": latency_ms, "cache_hit": self.cache_hit,
                "llm_calls": self.usage.calls, "prompt_tokens": self.usage.prompt_tokens,
                "completion_tokens": self.usage.completion_tokens, "steps": self.steps,
                "stop_reason": self.stop_reason}
