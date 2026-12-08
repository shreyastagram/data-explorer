"""A scripted LLM + fake database wired into the agent through AgentDeps (no monkeypatching)."""
from __future__ import annotations

import asyncio
import copy

from app.agent import AgentDeps, ask
from app.agent.conversation import PriorTurn
from app.agent.events import CONTRACT
from app.clients.llm import ChatResult


class AgentHarness:
    """`script(responses, db)` sets what the model replies and what queries return; `run(q)` asks."""

    def __init__(self):
        self.calls: dict = {}
        self.deps: AgentDeps | None = None

    def script(self, responses, db=lambda sql: (["n"], [[42]]), prompt_tokens=100, summary="Answer.") -> dict:
        calls = {"chat": 0, "sql": [], "messages": [], "summary": []}

        async def chat(messages, usage, tools=None, json_schema=None, max_tokens=None):
            usage.calls += 1
            usage.prompt_tokens += prompt_tokens
            calls["messages"].append(copy.deepcopy(messages))
            r = responses[calls["chat"]]
            calls["chat"] += 1
            if isinstance(r, Exception):
                raise r
            return r

        async def stream_chat(messages, usage):
            usage.calls += 1
            calls["summary"].append(messages)
            yield summary

        def run_query(sql):
            calls["sql"].append(sql)
            return db(sql)

        self.deps, self.calls = AgentDeps(chat=chat, stream_chat=stream_chat, run_query=run_query), calls
        return calls

    def run(self, question: str, user_sql: str | None = None, history: list[PriorTurn] = ()) -> list[tuple[str, dict]]:
        """Run one message; every event is checked against the SSE contract (agent/events.py)."""
        async def collect():
            return [e async for e in ask(question, user_sql, deps=self.deps, history=history)]
        events = asyncio.run(collect())
        for name, payload in events:
            assert name in CONTRACT, f"event {name!r} is not in the contract"
            CONTRACT[name].model_validate(payload)
        assert events[0][0] == "run" and events[-1][0] == "done"
        return events


def tool(name, **args) -> ChatResult:
    return ChatResult(content="", tool_calls=[{"name": name, "arguments": args}])


def sql_call(sql="SELECT count() AS n FROM trips", final=True, **kw) -> ChatResult:
    return tool("run_sql", sql=sql, need_followup=not final, chart_type="table", x="n", y=[], title="t", **kw)


def names(events):
    return [e for e, _ in events]


def of(events, name):
    return [d for e, d in events if e == name]


Q1 = "SELECT toDate(pickup_at) AS day, count() AS n FROM trips GROUP BY day ORDER BY n DESC"
Q2 = "SELECT toHour(pickup_at) AS hour, count() AS n FROM trips GROUP BY hour ORDER BY hour"
Q3 = "SELECT pu_location_id, count() AS n FROM trips GROUP BY pu_location_id ORDER BY n DESC"
Q4 = "SELECT vendor_id, count() AS n FROM trips GROUP BY vendor_id ORDER BY n DESC"


def steps(events):
    """Finished tool steps (each step streams a "running" event first)."""
    return [d for e, d in events if e == "step" and d["status"] != "running"]
