"""Ask pipeline: one-shot path, plan cache, user-edited SQL, events and presentation."""
import json

from app.clients.llm import ChatResult
from app.storage import plan_cache
from support.agent import Q1, Q2, Q3, Q4, names, sql_call, tool


def test_one_shot_answer_costs_one_planning_call(agent):
    calls = agent.script([sql_call()])
    ev = agent.run("how many trips?")
    assert names(ev) == ["run", "activity", "activity", "step", "step", "result", "activity", "token", "activity",
                         "activity", "done"]
    acts = [(d["id"], d["state"]) for e, d in ev if e == "activity"]
    assert acts == [("plan-1", "running"), ("plan-1", "done"), ("answer", "running"), ("answer", "done"),
                    ("check", "done")]
    plan_done = [d for e, d in ev if e == "activity"][1]
    assert plan_done["detail"] == "chose run_sql" and plan_done["ms"] >= 0
    step_running, step_ok = [d for e, d in ev if e == "step"]
    assert step_running["status"] == "running" and step_ok["status"] == "ok" and step_ok["preview"]["rows"] == [[42]]
    assert ev[0][1]["kind"] == "data" and len(ev[0][1]["run_id"]) == 12
    done = ev[-1][1]
    assert done["status"] == "ok" and done["stop_reason"] == "answered" and done["steps"] == 1
    assert calls["chat"] == 1 and done["llm_calls"] == 2  # 1 plan + 1 summary
    assert calls["sql"][0].endswith("LIMIT 1000")


def test_tool_call_as_plain_text_is_parsed(agent):
    args = {"sql": "SELECT count() AS n FROM trips"}  # need_followup omitted -> answer
    agent.script([ChatResult(content="```json\n" + json.dumps({"name": "run_sql", "arguments": args}) + "\n```")])
    assert agent.run("how many trips?")[-1][1]["status"] == "ok"


def test_prose_reply_falls_back_to_structured_json(agent):
    j = json.dumps({"action": "run_sql", "sql": "SELECT count() AS n FROM trips"})
    calls = agent.script([ChatResult(content="Sure! Let me count."), ChatResult(content=j)])
    ev = agent.run("how many trips?")
    assert ev[-1][1]["status"] == "ok" and calls["chat"] == 2


def test_cannot_answer(agent):
    calls = agent.script([tool("cannot_answer", reason="No weather data.")])
    ev = agent.run("weather?")
    assert ("cannot_answer", {"reason": "No weather data."}) in ev
    assert ev[-1][1]["status"] == ev[-1][1]["stop_reason"] == "cannot_answer" and not calls["sql"]


def test_empty_result_skips_summary_llm(agent):
    agent.script([sql_call()], db=lambda sql: (["n"], []))
    ev = agent.run("trips in 1999?")
    assert dict(ev)["result"]["row_count"] == 0
    assert "no rows" in dict(ev)["token"]["text"] and ev[-1][1]["llm_calls"] == 1


def test_plan_cache_skips_the_agent(agent):
    calls = agent.script([sql_call()])
    agent.run("How many trips?")
    ev = agent.run("how many   trips")  # normalized to the same key
    assert calls["chat"] == 1 and ev[-1][1]["cache_hit"] is True and len(calls["sql"]) == 2


def test_best_effort_answers_are_not_cached(agent):
    calls = agent.script([sql_call(q, final=False) for q in (Q1, Q2, Q3, Q4)] + [sql_call()])
    agent.run("explore")
    agent.run("explore")
    assert calls["chat"] == 5  # second ask planned again


def test_multi_step_answers_are_not_cached(agent):
    calls = agent.script([sql_call(Q1, final=False), sql_call(Q2), sql_call(Q1, final=False), sql_call(Q2)])
    agent.run("busiest day by hour")
    ev = agent.run("busiest day by hour")
    assert calls["chat"] == 4 and ev[-1][1]["cache_hit"] is False and ev[-1][1]["steps"] == 2


def test_stale_cached_plan_falls_back_to_the_agent(agent):
    plan_cache.put_plan("how many trips", {"sql": "SELECT dropped_column FROM trips", "chart_type": "table"})
    calls = agent.script([sql_call()])
    ev = agent.run("how many trips")
    assert ev[-1][1]["status"] == "ok" and ev[-1][1]["cache_hit"] is False and calls["chat"] == 1


def test_user_edited_sql_is_guardrailed(agent):
    calls = agent.script([])
    ev = agent.run("edit", user_sql="DELETE FROM trips WHERE 1")
    assert dict(ev)["error"]["code"] == "unsafe_query" and not calls["sql"] and calls["chat"] == 0
    assert dict(ev)["done"]["stop_reason"] == "blocked"


def test_coded_columns_are_labeled_before_summary(agent):
    sql = "SELECT payment_type, count() AS n FROM trips GROUP BY payment_type"
    agent.script([sql_call(sql)], db=lambda s: (["payment_type", "n"], [[1, 10], [2, 5], [42, 1]]))
    rows = dict(agent.run("cash vs card?"))["result"]["rows"]
    assert rows == [["Credit card", 10], ["Cash", 5], [42, 1]]
