import pytest

from app.sql.guardrails import InvalidQuery, UnsafeQuery, validate_sql

MAX = 1000


@pytest.mark.parametrize("sql", [
    "SELECT toHour(pickup_at) AS h, avg(trip_distance) FROM trips GROUP BY h ORDER BY h",
    "SELECT z.zone, sum(t.total_amount) AS revenue FROM trips t JOIN zones z ON t.pu_location_id = z.location_id "
    "GROUP BY z.zone ORDER BY revenue DESC LIMIT 10",
    "WITH d AS (SELECT toDate(pickup_at) AS day, count() AS n FROM trips GROUP BY day) "
    "SELECT day, n, n - lagInFrame(n) OVER (ORDER BY day) AS diff FROM d ORDER BY day",
    "SELECT count() FROM taxi.trips",
    "SELECT * FROM trips LIMIT 5",
    "SELECT borough FROM zones UNION ALL SELECT zone FROM zones",
    "SELECT arrayMap(x -> x * 2, [1, 2]) AS a FROM zones LIMIT 1",
    "SELECT day FROM (SELECT toDate(pickup_at) AS day FROM trips) AS s GROUP BY day",
])
def test_allows_safe_selects(sql):
    out = validate_sql(sql, MAX)
    assert "LIMIT" in out.upper()


@pytest.mark.parametrize("sql", [
    "DROP TABLE trips",
    "DELETE FROM trips WHERE 1=1",
    "ALTER TABLE trips DELETE WHERE 1=1",
    "INSERT INTO trips SELECT * FROM trips",
    "TRUNCATE TABLE trips",
    "CREATE TABLE x (a Int8) ENGINE = Memory",
    "SELECT 1; DROP TABLE trips",
    "SELECT * FROM trips_raw",
    "SELECT * FROM system.users",
    "SELECT * FROM default.secret",
    "SELECT * FROM url('http://evil/x.csv', CSV)",
    "SELECT * FROM numbers(1000000000000)",
    "SELECT * FROM file('/etc/passwd', 'LineAsString')",
    "SELECT sleep(3) FROM zones",
    "SELECT count() FROM trips SETTINGS max_execution_time = 1000",
    "SELECT * FROM rejected_rows",
    "SET readonly = 0",
    "SHOW TABLES",
    "GRANT ALL ON *.* TO explorer",
    "SELECT * FROM (SELECT * FROM system.tables)",
    "WITH x AS (SELECT * FROM trips_raw) SELECT * FROM x",
])
def test_blocks_unsafe(sql):
    with pytest.raises(UnsafeQuery):
        validate_sql(sql, MAX)


@pytest.mark.parametrize("sql", [
    "",
    "SELEC count() FROM trips",
    "SELECT driver_name FROM trips",
    "SELECT weather FROM trips",
    "SELECT * FROM zones INTO OUTFILE '/tmp/x'",  # unparseable → never executed
])
def test_invalid(sql):
    with pytest.raises(InvalidQuery):
        validate_sql(sql, MAX)


def test_limit_added_when_missing():
    assert validate_sql("SELECT pickup_at FROM trips", MAX).endswith("LIMIT 1000")


def test_limit_capped_when_too_large():
    out = validate_sql("SELECT pickup_at FROM trips LIMIT 999999999", MAX)
    assert "999999999" not in out and out.endswith("LIMIT 1000")


def test_small_limit_kept():
    assert validate_sql("SELECT pickup_at FROM trips LIMIT 10", MAX).endswith("LIMIT 10")


def test_union_wrapped_with_limit():
    out = validate_sql("SELECT zone FROM zones UNION ALL SELECT borough FROM zones", MAX)
    assert out.upper().startswith("SELECT * FROM (") and out.endswith("LIMIT 1000")
