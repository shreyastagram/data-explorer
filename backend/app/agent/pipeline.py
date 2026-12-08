"""Entry point for one message: small talk | user-edited SQL | plan cache hit | agent loop → result + answer.

Yields (event, payload) pairs following the contract in events.py.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator

from pydantic import ValidationError

from ..clients.llm import LLMError
from ..core.config import settings
from ..core.logging import run_id_var
from ..sql.guardrails import InvalidQuery, UnsafeQuery
from ..storage import plan_cache
from .charts import chart_spec
from .conversation import (
    WRITE_REFUSAL,
    PriorTurn,
    asks_to_change_data,
    classify_small_talk,
    small_talk_reply,
    uses_data_context,
)
from .deps import AgentDeps
from .events import activity, error
from .execution import DatabaseUnavailable, QueryError, classify, execute
from .grounding import result_numbers, unverified_numbers
from .loop import AgentRun
from .models import ChartArgs, SqlPlan
from .observation import Query
from .prompts import summary_messages
from .state import AskState, Stop

log = logging.getLogger("agent")
Events = AsyncIterator[tuple[str, dict]]
NO_ROWS = "The query ran successfully but returned no rows for this question."


async def ask(question: str, user_sql: str | None = None, deps: AgentDeps | None = None,
              history: list[PriorTurn] = ()) -> Events:
    """`user_sql`: a user-edited query; skips the agent but goes through the same guardrails.
    `history`: earlier turns of this conversation (most recent last), for follow-up questions."""
    deps = deps or AgentDeps.default()
    history = list(history)[-settings.history_turns:]
    run_id = uuid.uuid4().hex[:12]
    token = run_id_var.set(run_id)
    t0, st = time.monotonic(), AskState()
    small_talk = None if user_sql else classify_small_talk(question)
    kind = "user_sql" if user_sql else "conversation" if small_talk else "data"
    try:
        yield "run", {"run_id": run_id, "kind": kind}
        if small_talk:
            st.outcome, st.stop_reason = "reply", Stop.SMALL_TALK
            yield "token", {"text": small_talk_reply(small_talk)}
        elif not user_sql and asks_to_change_data(question):
            st.outcome, st.stop_reason = "blocked", Stop.BLOCKED
            yield "cannot_answer", {"reason": WRITE_REFUSAL}
        else:
            async for event in _route(question, st, user_sql, deps, history):
                yield event
    except LLMError as e:
        st.stop_reason = Stop.LLM_ERROR
        yield error(e.code, str(e))
    except DatabaseUnavailable as e:
        st.stop_reason = Stop.DB_UNAVAILABLE
        yield error(e.code, str(e))
    except InvalidQuery as e:
        st.outcome = "invalid"
        yield error(e.code, str(e))
    except (asyncio.CancelledError, GeneratorExit):
        st.outcome = "cancelled"  # client disconnected or pressed Stop
        raise
    finally:
        latency = int((time.monotonic() - t0) * 1000)
        plan_cache.log_question(question=question, status=st.outcome, cache_hit=int(st.cache_hit),
                                prompt_tokens=st.usage.prompt_tokens, completion_tokens=st.usage.completion_tokens,
                                llm_calls=st.usage.calls, latency_ms=latency, sql=st.sql)
        log.info("ask kind=%s status=%s stop=%s steps=%d calls=%d tokens=%d/%d history=%d %dms", kind, st.outcome,
                 st.stop_reason, st.steps, st.usage.calls, st.usage.prompt_tokens, st.usage.completion_tokens,
                 len(history), latency)
        run_id_var.reset(token)
    yield "done", st.done_event(latency)


async def _route(question: str, st: AskState, user_sql: str | None, deps: AgentDeps,
                 history: list[PriorTurn]) -> Events:
    cacheable = settings.plan_cache_enabled and not uses_data_context(history)  # follow-ups depend on context
    if user_sql:
        source = _from_user_sql(question, st, user_sql, deps)
    elif cacheable and (cached := plan_cache.get_plan(question)) and (
            hit := await _try_cached(question, st, cached, deps)):
        source = hit
    else:
        source = _from_agent(question, st, deps, history, cacheable)
    async for ev in source:
        yield ev


def _step(sql: str, purpose: str, status: str, **extra) -> tuple[str, dict]:
    return "step", {"id": "q1", "tool": "run_sql", "sql": sql, "purpose": purpose, "status": status, **extra}


async def _from_user_sql(question: str, st: AskState, sql: str, deps: AgentDeps) -> Events:
    """One guarded run; errors are final (the user is driving, not the model)."""
    purpose = "your edited SQL"
    yield _step(sql, purpose, "running")
    st.steps, t = 1, time.monotonic()
    try:
        st.sql, columns, rows = await execute(deps, sql)
    except DatabaseUnavailable as e:
        yield _step(sql, purpose, "error", detail=str(e), ms=_ms(t))
        raise
    except UnsafeQuery as e:
        st.outcome, st.stop_reason = "blocked", Stop.BLOCKED
        yield _step(sql, purpose, "blocked", detail=str(e))
        yield error(e.code, str(e), sql)
        return
    except QueryError as e:
        f = classify(e)
        st.outcome = "blocked" if f.blocked else "invalid"
        st.stop_reason = Stop.BLOCKED if f.blocked else st.stop_reason
        yield _step(sql, purpose, "error", detail=f.detail, ms=_ms(t))
        yield error(f.code, f"The query failed: {f.detail}", sql)
        return
    yield _step(sql, purpose, "ok", row_count=len(rows), ms=_ms(t))
    st.stop_reason = Stop.USER_SQL
    async for ev in _answer(question, st, SqlPlan(sql=sql, chart_type="bar", title="Edited query"), columns, rows, deps):
        yield ev


async def _try_cached(question: str, st: AskState, cached: dict, deps: AgentDeps) -> Events | None:
    """Re-run a cached plan. None if it no longer works (e.g. schema changed) → caller falls back to the agent."""
    t = time.monotonic()
    try:
        plan = SqlPlan.model_validate(cached)
        st.sql, columns, rows = await execute(deps, plan.sql)
    except (ValidationError, UnsafeQuery, *QueryError) as e:
        log.warning("cached plan no longer valid, re-planning: %s", e)
        st.sql = None
        return None
    st.cache_hit, st.stop_reason, st.steps, ms = True, Stop.CACHED, 1, _ms(t)

    async def events() -> Events:
        yield activity("cache", "cache", "Reusing the saved plan for this question", "done",
                       detail="no model call needed to write the SQL")
        yield _step(plan.sql, "saved plan, re-run on the latest data", "ok", row_count=len(rows), ms=ms)
        async for ev in _answer(question, st, plan, columns, rows, deps):
            yield ev
    return events()


async def _from_agent(question: str, st: AskState, deps: AgentDeps, history: list[PriorTurn],
                      cacheable: bool) -> Events:
    run = AgentRun(question, st, deps, history)
    async for ev in run.run():
        yield ev
    if run.ended:
        return
    if (picked := run.result()) is None:
        st.outcome = "invalid"
        yield run.failure_event()
        return
    q, chart = picked
    st.sql = q.sql
    # Cache only single-query answers: a multi-step answer bakes in values found by earlier steps
    # (e.g. "zone 237"), which go stale as data streams in, and a replay would lose that context.
    if cacheable and st.stop_reason == Stop.ANSWERED and len(run.queries) == 1:
        plan_cache.put_plan(question, SqlPlan(sql=q.plan.sql, **chart.chart_only()).model_dump())
    async for ev in _answer(question, st, chart, q.columns, q.rows, deps, notes=[x for x in run.queries if x is not q],
                            history=history):
        yield ev


async def _answer(question: str, st: AskState, chart: ChartArgs, columns: list[str], rows: list[list],
                  deps: AgentDeps, notes: list[Query] = (), history: list[PriorTurn] = ()) -> Events:
    truncated = len(rows) >= settings.max_rows
    yield "result", {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated,
                     "sql": st.sql, "chart": chart_spec(chart, columns, rows)}
    if not rows:
        yield "token", {"text": NO_ROWS}
    else:
        label, t = "Writing the answer", time.monotonic()
        yield activity("answer", "answer", label)
        prompt = summary_messages(question, st.sql, columns, rows, truncated, notes,
                                  previous=history[-1].question if history else None)
        text = ""
        try:
            async for tok in deps.stream_chat(prompt, st.usage):
                text += tok
                yield "token", {"text": tok}
        except LLMError as e:
            # The result is already on screen; say the explanation failed instead of failing the whole answer.
            yield activity("answer", "answer", label, "failed", ms=_ms(t), detail=e.code)
            st.outcome = "ok"
            yield error(e.code, f"The result is shown, but the explanation could not be written: {e}")
            return
        yield activity("answer", "answer", label, "done", ms=_ms(t))
        # Deterministic guard against figures the model computed or mistyped: flag them instead of trusting them.
        missing = unverified_numbers(text, result_numbers([*rows, *(r for q in notes for r in q.rows)]))
        yield activity("check", "check", "Checking numbers against the result", "failed" if missing else "done",
                       detail=f"not in the query result: {', '.join(missing[:5])}" if missing
                       else "every number is in the query result")
    st.outcome = "ok"


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
