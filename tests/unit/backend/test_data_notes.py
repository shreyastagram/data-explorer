"""Dataset caveats and the revenue definition reach every consumer: canonical SQL, LLM prompts, plan cache."""
import hashlib
import json

import pytest

from app.agent.prompts import SYSTEM_PROMPT, summary_messages
from app.core.config import settings
from app.sql.catalog import DATA_NOTES, REVENUE_SQL, notes_for
from app.sql.guardrails import validate_sql
from app.sql.queries import QUERIES
from app.storage import plan_cache


def test_revenue_excludes_no_charge_and_dispute():
    assert REVENUE_SQL == "sumIf(total_amount, payment_type NOT IN (3, 4))"


def test_canonical_revenue_query_uses_the_shared_definition():
    q = QUERIES["top_pickup_zones_by_revenue"]
    assert REVENUE_SQL in q and "sum(total_amount)" not in q


def test_rollup_uses_the_same_revenue_definition():
    rollup = open("infra/clickhouse/init/02_rollup.sql", encoding="utf-8").read()
    assert "sumIf(total_amount, payment_type NOT IN (3, 4)) AS sum_revenue" in rollup


@pytest.mark.parametrize("topic", ["Revenue", "NULL", "264", "Corona", "0 distance", "live stream", "2026-01-25"])
def test_system_prompt_carries_every_caveat(topic):
    assert all(note in SYSTEM_PROMPT for note in DATA_NOTES)
    assert any(topic in note for note in DATA_NOTES)


def test_sql_rules_state_the_revenue_formula_and_zone_grouping():
    rules = SYSTEM_PROMPT[SYSTEM_PROMPT.index("SQL rules:"):]
    assert f"Only for revenue / money earned: {REVENUE_SQL} AS revenue, never sum(total_amount)" in rules
    assert "Do not add this payment_type filter to any other metric" in rules
    assert "GROUP BY zones.location_id, zones.zone" in rules  # a valid ClickHouse pattern (id + selected name)


def test_summary_prompt_carries_only_the_caveats_relevant_to_the_sql():
    revenue_sql = f"SELECT borough, {REVENUE_SQL} AS revenue FROM trips JOIN zones ON pu_location_id = location_id"
    system = summary_messages("q", revenue_sql, ["x"], [[1]], False)[0]["content"]
    assert DATA_NOTES[0] in system and DATA_NOTES[2] in system  # revenue + zones
    assert "Do not invent data or causes" in system and "Mention a filter only if it appears in the SQL" in system


def test_summary_of_a_non_revenue_query_gets_no_revenue_caveat():
    """Regression (live run): 'Average fare by payment type' was summarised as 'excluding No charge and Dispute'."""
    sql = "SELECT payment_type, avg(fare_amount) AS avg_fare FROM trips GROUP BY payment_type"
    system = summary_messages("q", sql, ["x"], [[1]], False)[0]["content"]
    assert DATA_NOTES[0] not in system and "excludes No charge" not in system
    assert DATA_NOTES[3] in system  # averages include zero-fare trips


@pytest.mark.parametrize("sql,expected", [
    ("SELECT count() FROM trips", []),
    ("SELECT avg(passenger_count) FROM trips", [1, 3]),
    ("SELECT toDate(pickup_at) d, count() FROM trips GROUP BY d", [4, 5]),
])
def test_notes_for_matches_triggers(sql, expected):
    assert notes_for(sql) == [DATA_NOTES[i] for i in expected]


def test_llm_style_revenue_sql_passes_guardrails():
    sql = (f"SELECT z.zone, {REVENUE_SQL} AS revenue FROM trips t JOIN zones z ON t.pu_location_id = z.location_id "
           "GROUP BY z.zone ORDER BY revenue DESC LIMIT 10")
    assert "sumIf" in validate_sql(sql, 1000)


def test_plans_cached_by_the_previous_prompt_version_are_not_reused():
    question = "top zones by revenue"
    old_key = hashlib.sha256(f"{settings.llm_model_name}|v8|{question}".encode()).hexdigest()
    plan_cache._db().execute("INSERT INTO plan_cache (key, question, plan, created_at) VALUES (?, ?, ?, 0)",
                             (old_key, question, json.dumps({"sql": "SELECT sum(total_amount) FROM trips"})))
    assert plan_cache.PROMPT_VERSION == "v9"
    assert plan_cache.get_plan(question) is None
