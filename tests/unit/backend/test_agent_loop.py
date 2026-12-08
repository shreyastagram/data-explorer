"""Agent loop: multi-step reasoning, error recovery, hard stops."""
from clickhouse_connect.driver.exceptions import ClickHouseError

from app.clients.llm import ChatResult, LLMError
from app.core.config import settings
from support.agent import Q1, Q2, Q3, Q4, names, sql_call, steps, tool


def test_multi_step_feeds_compact_observation_back(agent):
    def db(sql):
        if "toDate" in sql:
            return ["day", "n"], [["2026-01-15", 130000], ["2026-01-16", 120000]]
        return ["hour", "n"], [[h, 1000 + h] for h in range(24)]
    calls = agent.script([sql_call(Q1, final=False, purpose="busiest day"),
                                   sql_call(Q2, final=True)], db=db)
    ev = agent.run("busiest day, by hour")
    done = ev[-1][1]
    assert done["status"] == "ok" and done["steps"] == 2 and calls["chat"] == 2
    second_prompt = calls["messages"][1]
    obs = second_prompt[-1]
    assert obs["role"] == "tool" and obs["content"].startswith("q1 ok: 2 rows")
    assert "day,n\n2026-01-15,130000" in obs["content"]
    assert second_prompt[-2]["tool_calls"][0]["function"]["name"] == "run_sql"
    assert dict(ev)["result"]["columns"] == ["hour", "n"]
    assert [s["id"] for s in steps(ev)] == ["q1", "q2"]
    assert "Earlier step q1 (busiest day)" in calls["summary"][0][1]["content"]


def test_history_is_append_only_for_prompt_cache_reuse(agent):
    calls = agent.script([sql_call(Q1, final=False), sql_call(Q2, final=False), tool("final_answer", query_id="q1")])
    agent.run("q")
    first, second, third = calls["messages"]
    assert second[:len(first)] == first and third[:len(second)] == second


def test_final_answer_can_pick_an_earlier_result(agent):
    def db(sql):
        return (["day", "n"], [["d", 1], ["e", 2]]) if "toDate" in sql else (["hour", "n"], [[1, 1]])
    agent.script([sql_call(Q1, final=False), sql_call(Q2, final=False),
                           tool("final_answer", query_id=1, chart_type="bar", x="day", y="n", title="By day")], db=db)
    ev = agent.run("q")
    res = dict(ev)["result"]
    assert "toDate" in res["sql"] and res["chart"] == {"type": "bar", "x": "day", "y": ["n"], "title": "By day"}


def test_invalid_sql_error_is_fed_back_and_repaired(agent):
    calls = agent.script([sql_call("SELECT driver_name FROM trips"), sql_call()])
    ev = agent.run("who drives?")
    assert ev[-1][1]["status"] == "ok" and calls["chat"] == 2
    assert calls["messages"][1][-1]["content"].startswith("q1 error: Unknown column 'driver_name'")
    assert [s["status"] for s in steps(ev)] == ["error", "ok"]


def test_clickhouse_error_is_fed_back(agent):
    def db(sql):
        if "bad" in sql:
            raise ClickHouseError("Code: 43. DB::Exception: Illegal type of argument. (ILLEGAL_TYPE_OF_ARGUMENT)")
        return ["n"], [[1]]
    calls = agent.script([sql_call("SELECT count() AS bad FROM trips"), sql_call()], db=db)
    assert agent.run("q")[-1][1]["status"] == "ok"
    assert "Illegal type of argument" in calls["messages"][1][-1]["content"]


def test_timeout_gets_a_hint_to_aggregate(agent):
    def db(sql):
        if "slow" in sql:
            raise ClickHouseError("DB::Exception: Timeout exceeded: elapsed 10 s. (TIMEOUT_EXCEEDED)")
        return ["n"], [[1]]
    calls = agent.script([sql_call("SELECT count() AS slow FROM trips"), sql_call()], db=db)
    assert agent.run("q")[-1][1]["status"] == "ok"
    assert "more selective or aggregated" in calls["messages"][1][-1]["content"]


def test_unsafe_sql_mid_loop_stops_without_feedback_or_execution(agent):
    calls = agent.script([sql_call(Q1, final=False), sql_call("DROP TABLE trips")])
    ev = agent.run("drop it")
    assert dict(ev)["error"]["code"] == "unsafe_query" and ev[-1][1]["status"] == ev[-1][1]["stop_reason"] == "blocked"
    assert len(calls["sql"]) == 1 and calls["chat"] == 2


def test_access_denied_from_clickhouse_is_blocked(agent):
    def db(sql):
        raise ClickHouseError("DB::Exception: explorer: Not enough privileges. (ACCESS_DENIED)")
    agent.script([sql_call()], db=db)
    ev = agent.run("q")
    assert dict(ev)["error"]["code"] == "unsafe_query" and ev[-1][1]["status"] == "blocked"


def test_unknown_tool_and_bad_arguments_are_corrected(agent):
    calls = agent.script([tool("delete_everything"), tool("run_sql", purpose="x"), sql_call()])
    ev = agent.run("q")
    assert ev[-1][1]["status"] == "ok" and calls["chat"] == 3
    assert "unknown tool 'delete_everything'" in calls["messages"][1][-1]["content"]
    assert "invalid run_sql arguments (sql" in calls["messages"][2][-1]["content"]


def test_final_answer_before_any_query_is_rejected(agent):
    calls = agent.script([tool("final_answer", query_id="q1"), sql_call()])
    assert agent.run("q")[-1][1]["status"] == "ok"
    assert "no successful query yet" in calls["messages"][1][-1]["content"]


def test_unusable_reply_is_retried_as_a_step(agent):
    calls = agent.script([ChatResult(content="hmm"), ChatResult(content="not json"), sql_call()])
    assert agent.run("q")[-1][1]["status"] == "ok"
    assert "not a valid tool call" in calls["messages"][2][-1]["content"]


def test_step_limit_answers_with_latest_successful_result(agent):
    calls = agent.script([sql_call(q, final=False) for q in (Q1, Q2, Q3, Q4)])
    ev = agent.run("explore forever")
    done = ev[-1][1]
    assert calls["chat"] == settings.agent_max_steps == 4
    assert done["status"] == "ok" and done["stop_reason"] == "step_limit"
    assert "vendor_id" in dict(ev)["result"]["sql"]


def test_step_limit_without_any_success_is_an_error(agent):
    calls = agent.script([sql_call("SELECT driver_name FROM trips")] * 4)
    ev = agent.run("q")
    err = dict(ev)["error"]
    assert err["code"] == "invalid_query" and "step limit" in err["message"] and "driver_name" in err["message"]
    assert ev[-1][1]["status"] == "invalid" and not calls["sql"]


def test_repeated_identical_query_is_not_reexecuted_and_stops(agent):
    calls = agent.script([sql_call(Q1, final=False), sql_call(Q1 + " ", final=False),
                                   sql_call(Q1.lower(), final=False)])
    ev = agent.run("q")
    done = ev[-1][1]
    assert len(calls["sql"]) == 1 and done["stop_reason"] == "repeated_query" and done["status"] == "ok"
    assert "skipped: identical to q1" in calls["messages"][2][-1]["content"]


def test_token_budget_stops_the_loop(agent, monkeypatch):
    monkeypatch.setattr(settings, "agent_token_budget", 150)
    calls = agent.script([sql_call(Q1, final=False), sql_call(Q2, final=False)], prompt_tokens=200)
    ev = agent.run("q")
    assert calls["chat"] == 1 and ev[-1][1]["stop_reason"] == "token_budget" and ev[-1][1]["status"] == "ok"


def test_deadline_stops_the_loop(agent, monkeypatch):
    monkeypatch.setattr(settings, "agent_deadline_s", -1)
    calls = agent.script([sql_call()])
    ev = agent.run("q")
    assert calls["chat"] == 0 and dict(ev)["error"]["code"] == "invalid_query"
    assert ev[-1][1]["stop_reason"] == "deadline"


def test_llm_failure_mid_loop_degrades_to_best_result(agent):
    calls = agent.script([sql_call(Q1, final=False), LLMError("LLM unreachable")])
    ev = agent.run("q")
    assert ev[-1][1]["status"] == "ok" and ev[-1][1]["stop_reason"] == "llm_error" and len(calls["sql"]) == 1


def test_llm_unavailable_before_any_result(agent):
    agent.script([LLMError("LLM unreachable")])
    ev = agent.run("anything")
    assert dict(ev)["error"]["code"] == "llm_unavailable" and names(ev)[-1] == "done"


def test_unreachable_database_stops_at_once_instead_of_asking_the_model_to_fix_sql(agent):
    from clickhouse_connect.driver.exceptions import OperationalError

    def db(sql):
        raise OperationalError("HTTPConnectionPool(host='clickhouse', port=8123): Max retries exceeded")
    calls = agent.script([sql_call(), sql_call("SELECT 2 AS n")], db=db)
    ev = agent.run("trips per day")
    err, done = dict(ev)["error"], ev[-1][1]
    assert err["code"] == "db_unavailable" and err["retryable"] is True
    assert calls["chat"] == 1 and len(calls["sql"]) == 1 and done["stop_reason"] == "db_unavailable"
    assert [s["status"] for s in steps(ev)] == ["error"]


def test_server_side_operational_error_is_still_fixable(agent):
    from clickhouse_connect.driver.exceptions import OperationalError

    def db(sql):
        if "bad" in sql:
            raise OperationalError("Code: 47. DB::Exception: Unknown identifier 'x'. (UNKNOWN_IDENTIFIER)")
        return ["n"], [[1]]
    calls = agent.script([sql_call("SELECT bad"), sql_call()], db=db)
    assert agent.run("q")[-1][1]["status"] == "ok" and calls["chat"] == 2


def test_access_denied_finishes_its_step_as_blocked(agent):
    def db(sql):
        raise ClickHouseError("DB::Exception: explorer: Not enough privileges. (ACCESS_DENIED)")
    agent.script([sql_call()], db=db)
    ev = agent.run("q")
    assert [s["status"] for s in steps(ev)] == ["blocked"] and dict(ev)["error"]["code"] == "unsafe_query"
    assert not [d for e, d in ev if e == "step" and d["status"] == "running"][1:]


def test_llm_outage_reports_llm_error_stop(agent):
    agent.script([LLMError("Ollama unreachable", "llm_unavailable")])
    done = agent.run("q")[-1][1]
    assert done["stop_reason"] == "llm_error" and done["status"] == "error"
