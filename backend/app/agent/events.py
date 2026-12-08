"""The SSE event contract of POST /api/ask. Mirrored by frontend/src/types/events.ts; change both together.

Order of one run:
  run → (activity | step)* → [result] → token* → (cannot_answer | error)? → done
- `activity` and `step` are upserts keyed by `id`: a "running" event is later replaced by its outcome.
- Every event carries an SSE `id` (sequence number, set by the API layer) so a client can drop duplicates.
- Activities describe real work as it happens (model calls, tool runs, writing the answer); they never contain
  model reasoning. `done` is always last, also after errors.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

RouteKind = Literal["data", "conversation", "user_sql"]
ActivityKind = Literal["route", "plan", "cache", "answer", "check"]
State = Literal["running", "done", "failed"]
StepStatus = Literal["running", "ok", "error", "repeat", "blocked"]


class RunEvent(BaseModel):
    run_id: str
    kind: RouteKind


class ActivityEvent(BaseModel):
    id: str
    kind: ActivityKind
    label: str  # user-facing, e.g. "Planning the next step"
    state: State
    ms: int | None = None
    detail: str | None = None  # outcome, e.g. "chose run_sql"


class Preview(BaseModel):
    columns: list[str]
    rows: list[list]


class StepEvent(BaseModel):
    id: str  # q1, q2, ...
    tool: str = "run_sql"
    status: StepStatus
    sql: str
    purpose: str = ""
    row_count: int | None = None
    ms: int | None = None
    detail: str | None = None
    preview: Preview | None = None  # first rows of an intermediate result


class ChartModel(BaseModel):
    type: Literal["line", "bar", "table"]
    x: str | None
    y: list[str]
    title: str


class ResultEvent(BaseModel):
    columns: list[str]
    rows: list[list]
    row_count: int
    truncated: bool
    sql: str | None
    chart: ChartModel


class TokenEvent(BaseModel):
    text: str


class CannotAnswerEvent(BaseModel):
    reason: str


class ErrorEvent(BaseModel):
    code: str
    message: str
    sql: str | None = None
    retryable: bool = False


class DoneEvent(BaseModel):
    status: str  # ok | reply | cannot_answer | blocked | invalid | error
    latency_ms: int
    cache_hit: bool
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    steps: int
    stop_reason: str


CONTRACT: dict[str, type[BaseModel]] = {
    "run": RunEvent, "activity": ActivityEvent, "step": StepEvent, "result": ResultEvent, "token": TokenEvent,
    "cannot_answer": CannotAnswerEvent, "error": ErrorEvent, "done": DoneEvent,
}
RETRYABLE = {"llm_unavailable", "llm_timeout", "llm_rate_limited", "query_timeout", "network", "busy", "db_unavailable"}


def activity(id: str, kind: ActivityKind, label: str, state: State = "running", **extra) -> tuple[str, dict]:
    return "activity", {"id": id, "kind": kind, "label": label, "state": state,
                        **{k: v for k, v in extra.items() if v is not None}}


def error(code: str, message: str, sql: str | None = None) -> tuple[str, dict]:
    return "error", {"code": code, "message": message, "sql": sql, "retryable": code in RETRYABLE}
