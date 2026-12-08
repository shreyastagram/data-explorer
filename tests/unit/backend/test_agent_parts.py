"""Pure pieces of the agent: observations, chart specs, tool-argument coercion."""
from app.agent.charts import chart_spec
from app.agent.models import RunSql, SqlPlan
from app.agent.observation import Query, observation
from app.core.config import settings


def test_observation_is_bounded():
    rows = [[i, "x" * 100, 1 / 3] for i in range(500)]
    q = Query("q1", "SELECT", RunSql(sql="SELECT 1"), ["i", "s", "f"], rows)
    obs = observation(q)
    lines = obs.splitlines()
    assert lines[0] == f"q1 ok: 500 rows (first {settings.agent_observation_rows})"
    assert len(lines) == 3 + settings.agent_observation_rows and lines[-1].startswith("Next: if this answers")
    assert lines[2] == "0," + "x" * 37 + "...,0.333333"


def test_chart_spec_falls_back_to_valid_columns():
    plan = SqlPlan(sql="x", chart_type="bar", x="missing", y=["nope"])
    spec = chart_spec(plan, ["zone", "revenue"], [["A", 1.0], ["B", 2.0]])
    assert spec == {"type": "bar", "x": "zone", "y": ["revenue"], "title": ""}


def test_sloppy_chart_args_are_coerced():
    p = RunSql.model_validate({"sql": "SELECT 1", "chart_type": "pie", "y": "fare", "need_followup": "true"})
    assert p.chart_type == "table" and p.y == ["fare"] and p.final is False
