"""Database-level guardrails: the read-only user, enforced by ClickHouse itself."""
import pytest
from clickhouse_connect.driver.exceptions import DatabaseError


@pytest.mark.parametrize("sql", [
    "INSERT INTO zones VALUES (999, 'x', 'x', 'x')",
    "SELECT count() FROM trips_raw",
    "SELECT count() FROM rejected_rows",
    "DROP TABLE zones",
])
def test_readonly_user_is_enforced_by_clickhouse(explorer, sql):
    with pytest.raises(DatabaseError):
        explorer.query(sql) if sql.startswith("SELECT") else explorer.command(sql)


def test_readonly_user_cannot_raise_time_limit(explorer):
    with pytest.raises(DatabaseError):
        explorer.query("SELECT 1", settings={"max_execution_time": 3600})
