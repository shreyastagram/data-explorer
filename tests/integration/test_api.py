"""HTTP API: user-edited SQL goes through the same guardrails and limits."""
from support.integration import ask


def test_api_blocks_unsafe_user_sql():
    ev = ask("edited", sql="DROP TABLE trips")
    assert ev["error"]["code"] == "unsafe_query" and ev["done"]["status"] == "blocked"


def test_api_runs_safe_user_sql_with_row_limit():
    ev = ask("edited", sql="SELECT pickup_at FROM trips")
    assert ev["result"]["row_count"] == 1000 and ev["result"]["truncated"] is True
