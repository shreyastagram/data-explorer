"""The 3 canonical queries: rollup matches raw; day-over-day edge cases."""
import pytest

from app.sql.queries import OPTIMIZED, QUERIES
from support.integration import approx_rows


@pytest.mark.parametrize("name", list(QUERIES))
def test_optimized_query_matches_raw(ch, name):
    ch.command("SYSTEM REFRESH VIEW taxi.trips_hourly")
    ch.command("SYSTEM WAIT VIEW taxi.trips_hourly")
    raw, fast = ch.query(QUERIES[name]), ch.query(OPTIMIZED[name])
    assert raw.column_names == fast.column_names
    assert fast.result_rows == approx_rows(raw.result_rows)


def test_day_over_day_fills_missing_days_and_marks_partial(ch):
    pickups = ["2026-01-01 10:00:00", "2026-01-01 23:30:00", "2026-01-03 23:10:00", "2026-01-03 23:20:00",
               "2026-01-04 09:00:00"]
    fake = "WITH trips AS (SELECT arrayJoin([{}]) AS pickup_at) ".format(
        ", ".join(f"toDateTime('{p}')" for p in pickups))
    rows = [(str(d), *rest) for d, *rest in ch.query(fake + QUERIES["day_over_day_trips"]).result_rows]
    assert rows == [
        ("2026-01-01", 2, None, None, 0),
        ("2026-01-02", 0, -2, -100.0, 0),   # missing day filled with 0
        ("2026-01-03", 2, 2, None, 0),      # change vs 0 → no %
        ("2026-01-04", 1, -1, -50.0, 1),    # last pickup before 23:00 → partial
    ]


def test_revenue_counts_only_charged_trips(ch):
    """No charge (3) and Dispute (4) add trips but no revenue; every pickup is still counted in `trips`."""
    fake = ("WITH trips AS (SELECT * FROM values('pu_location_id UInt16, payment_type UInt8, total_amount Float64', "
            "(1, 1, 10.0), (1, 4, 100.0), (2, 3, 50.0), (2, 2, 5.0), (2, 0, 7.5))) ")
    rows = ch.query(fake + QUERIES["top_pickup_zones_by_revenue"]).result_rows
    assert [(r[0], r[3], r[4]) for r in rows] == [(2, 12.5, 3), (1, 10.0, 2)]
