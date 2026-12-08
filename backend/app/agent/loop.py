"""The bounded agent loop: decide → act → observe, until answered or a hard stop.

- One-shot fast path: run_sql (need_followup=false) ends the loop. `reply` answers in words (no SQL).
- Errors and invalid calls are fed back as observations; unsafe SQL ends the run and is never fed back.
- Hard stops: max steps, prompt-token budget, deadline, repeated query. After ≥1 success, a hard stop
  (or an LLM failure) answers with the latest result instead of failing.
- History is append-only so the prompt prefix stays stable for the model server's prompt cache.
- Events: an `activity` per model decision (running → done/failed, with duration and the chosen tool) and a
  `step` per tool run (running → ok/error/repeat/blocked, with duration and a preview of the rows).
"""
from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator

from pydantic import ValidationError

from ..clients.llm import LLMError
from ..core.config import settings
from ..sql.guardrails import UnsafeQuery
from .conversation import PriorTurn, history_messages
from .deps import AgentDeps
from .events import activity, error
from .execution import DatabaseUnavailable, QueryError, classify, fetch, guard
from .models import ChartArgs, FinalAnswer, RunSql
from .observation import Query, normalize_sql, observation
from .prompts import DEFAULT_REFUSAL, DEFAULT_REPLY, SYSTEM_PROMPT
from .state import AskState, Stop
from .tools import decide

log = logging.getLogger("agent")
Events = AsyncIterator[tuple[str, dict]]
PREVIEW_ROWS = 5  # rows of each step's result streamed to the UI as an intermediate result


class AgentRun:
    """State of one loop run. `final` is set when the model (or a hard stop) picks the result to show."""

    def __init__(self, question: str, st: AskState, deps: AgentDeps, history: list[PriorTurn] = ()):
        self.st, self.deps = st, deps
        # A follow-up is marked as such: otherwise the 7B model re-sent the earlier SQL unchanged.
        ask = (f"Follow-up question: {question}\nWrite a new query for this follow-up: start from the earlier SQL and "
               "change what the follow-up asks for." if history else question)
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}, *history_messages(list(history)),
                         {"role": "user", "content": ask}]
        self.queries: list[Query] = []  # successful, in order
        self.seen: dict[str, str] = {}  # normalized validated SQL → query id
        self.repeats = 0
        self.last_error = self.last_sql = ""
        self.final: tuple[Query, ChartArgs] | None = None
        self.ended = False  # cannot_answer / blocked / reply: no query result to show

    # ---- loop ---------------------------------------------------------------------------------------

    async def run(self) -> Events:
        st, deadline = self.st, time.monotonic() + settings.agent_deadline_s
        st.stop_reason = Stop.STEP_LIMIT
        for turn in range(1, settings.agent_max_steps + 1):
            if time.monotonic() > deadline:
                st.stop_reason = Stop.DEADLINE
                return
            if st.usage.prompt_tokens > settings.agent_token_budget:
                st.stop_reason = Stop.TOKEN_BUDGET
                return
            aid = f"plan-{turn}"
            label = "Planning how to answer" if turn == 1 else "Planning the next step"
            yield activity(aid, "plan", label)
            t = time.monotonic()
            try:
                calls, unusable = await decide(self.deps, self.messages, st.usage)
            except LLMError as e:
                yield activity(aid, "plan", label, "failed", ms=_ms(t), detail=e.code)
                if not self.queries:
                    raise
                log.warning("LLM failed mid-loop, answering with %s: %s", self.queries[-1].id, e)
                st.stop_reason = Stop.LLM_ERROR
                return
            yield activity(aid, "plan", label, "failed" if unusable else "done", ms=_ms(t),
                           detail="reply was not a tool call, asking again" if unusable
                           else "chose " + ", ".join(str(c.get("name")) for c in calls))
            if unusable:
                self.messages += [{"role": "assistant", "content": ""},
                                  {"role": "user", "content": f"Error: your {unusable}. Call one of the tools."}]
                continue
            for call in calls:
                async for ev in self._dispatch(call.get("name"), call.get("arguments") or {}, turn):
                    yield ev
                if self.ended or self.final or st.stop_reason == Stop.REPEATED_QUERY:
                    return

    async def _dispatch(self, name: str | None, args: dict, turn: int) -> Events:
        self.messages.append({"role": "assistant", "content": "",
                              "tool_calls": [{"function": {"name": name, "arguments": args}}]})
        obs = None
        if name == "cannot_answer":
            self.st.outcome = self.st.stop_reason = Stop.CANNOT_ANSWER
            self.ended = True
            yield "cannot_answer", {"reason": args.get("reason") or DEFAULT_REFUSAL}
            return
        if name == "reply":
            if self.queries:  # numbers must come from a query result: show the latest result instead
                self.final, self.st.stop_reason = (self.queries[-1], self.queries[-1].plan), Stop.ANSWERED
                return
            self.st.outcome, self.st.stop_reason, self.ended = "reply", Stop.REPLIED, True
            yield "token", {"text": str(args.get("message") or args.get("reason") or "").strip() or DEFAULT_REPLY}
            return
        if name == "final_answer":
            obs = self._final_answer(args)
        elif name == "run_sql":
            async for ev in self._run_sql(args, turn):
                if ev[0] == "_obs":
                    obs = ev[1]["text"]
                else:
                    yield ev
            if self.ended:
                return
        else:
            obs = f"Error: unknown tool '{name}'. Use run_sql, final_answer, cannot_answer or reply."
        self.messages.append({"role": "tool", "content": obs, "tool_name": name or "unknown"})

    # ---- tools --------------------------------------------------------------------------------------

    def _final_answer(self, args: dict) -> str:
        try:
            fa = FinalAnswer.model_validate(args)
        except ValidationError as e:
            return f"Error: invalid final_answer arguments ({e.errors()[0]['msg']})."
        chosen = {q.id: q for q in self.queries}.get(fa.query_id) or (self.queries[-1] if self.queries else None)
        if chosen is None:
            return "Error: no successful query yet. Call run_sql first."
        self.final, self.st.stop_reason = (chosen, fa), Stop.ANSWERED
        return f"Showing {chosen.id}."

    async def _run_sql(self, args: dict, turn: int) -> Events:
        """Yields UI events, then ("_obs", {"text"}) with the observation for the model."""
        try:
            plan = RunSql.model_validate(args)
        except ValidationError as e:
            err = e.errors()[0]
            yield "_obs", {"text": f"Error: invalid run_sql arguments ({err['loc'][0]}: {err['msg']})."}
            return
        st = self.st
        st.steps += 1
        qid, self.last_sql = f"q{st.steps}", plan.sql
        step = {"id": qid, "tool": "run_sql", "sql": plan.sql, "purpose": plan.purpose}
        yield "step", {**step, "status": "running"}
        t = time.monotonic()
        try:
            safe = guard(plan.sql)
            if (prev := self.seen.get(normalize_sql(safe))) is not None:
                self.repeats += 1
                if self.repeats >= 2:
                    st.stop_reason = Stop.REPEATED_QUERY
                obs = f"{qid} skipped: identical to {prev}. Use final_answer with {prev} or try a different query."
                yield "step", {**step, "status": "repeat", "detail": obs, "ms": _ms(t)}
                yield "_obs", {"text": obs}
                return
            columns, rows = await fetch(self.deps, safe)
        except UnsafeQuery as e:
            yield "step", {**step, "status": "blocked", "detail": str(e)}
            yield self._block(e.code, str(e), plan.sql)
            return
        except DatabaseUnavailable as e:
            yield "step", {**step, "status": "error", "detail": str(e), "ms": _ms(t)}
            raise
        except QueryError as e:
            f = classify(e)
            if f.blocked:
                yield "step", {**step, "status": "blocked", "detail": f.detail, "ms": _ms(t)}
                yield self._block(f.code, f.detail, plan.sql)
                return
            self.last_error = f.detail
            hint = " Use a more selective or aggregated query." if f.code == "query_timeout" else ""
            obs = f"{qid} error: {f.detail}.{hint} Call run_sql again with a corrected query."
            yield "step", {**step, "status": "error", "detail": obs, "ms": _ms(t)}
            yield "_obs", {"text": obs}
            return
        q = Query(qid, safe, plan, columns, rows)
        self.queries.append(q)
        self.seen[normalize_sql(safe)] = qid
        yield "step", {**step, "status": "ok", "row_count": len(rows), "ms": _ms(t),
                       "preview": {"columns": columns, "rows": rows[:PREVIEW_ROWS]}}
        if plan.final:
            self.final, st.stop_reason = (q, plan), Stop.ANSWERED
        yield "_obs", {"text": observation(q)}

    def _block(self, code: str, message: str, sql: str) -> tuple[str, dict]:
        self.st.outcome = self.st.stop_reason = Stop.BLOCKED
        self.st.sql, self.ended = sql, True
        return error(code, message, sql)

    # ---- result -------------------------------------------------------------------------------------

    def result(self) -> tuple[Query, ChartArgs] | None:
        """The answer to show: the chosen result, else best effort (latest success), else None."""
        if self.final:
            return self.final
        return (self.queries[-1], self.queries[-1].plan) if self.queries else None

    def failure_event(self) -> tuple[str, dict]:
        reason = self.st.stop_reason.replace("_", " ")
        return error("invalid_query", f"Could not produce a working query ({reason})"
                     + (f": {self.last_error}" if self.last_error else "."), self.last_sql or None)


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
