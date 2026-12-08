from datetime import datetime

import pytest

from ingestion.config import month_window
from ingestion.data.schema import rows_to_table
from ingestion.data.validation import apply_rules, coerce_row
from support.samples import GOOD as GOOD_ROW

START, END = month_window("2026-01")


def test_month_window_rolls_year():
    assert month_window("2026-12") == (datetime(2026, 12, 1), datetime(2027, 1, 1))


def test_coerce_good_row():
    row, reason = coerce_row(GOOD_ROW)
    assert reason is None and row["pickup_at"] == datetime(2026, 1, 26, 10) and row["passenger_count"] is None


@pytest.mark.parametrize("patch,reason", [
    ({"fare_amount": "N/A"}, "malformed:fare_amount"),
    ({"pickup_at": None}, "missing:pickup_at"),
    ({"pickup_at": "not-a-date"}, "malformed:pickup_at"),
    ({"pu_location_id": 70000}, "malformed:pu_location_id"),
    ({"vendor_id": 1.5}, "malformed:vendor_id"),
    ({"trip_distance": float("nan")}, "malformed:trip_distance"),
    ({"payment_type": True}, "malformed:payment_type"),
])
def test_coerce_rejects(patch, reason):
    assert coerce_row({**GOOD_ROW, **patch}) == (None, reason)


@pytest.mark.parametrize("ts,expected", [
    ("2026-01-26T10:00:00", datetime(2026, 1, 26, 10)),          # naive = already NYC local, unchanged
    ("2026-01-26T15:00:00Z", datetime(2026, 1, 26, 10)),         # UTC → EST (UTC-5)
    ("2026-01-26T10:00:00-05:00", datetime(2026, 1, 26, 10)),
    ("2026-07-01T16:00:00+00:00", datetime(2026, 7, 1, 12)),     # summer: EDT (UTC-4)
])
def test_coerce_timestamps_to_nyc_local(ts, expected):
    row, reason = coerce_row({**GOOD_ROW, "pickup_at": ts})
    assert reason is None and row["pickup_at"] == expected and row["pickup_at"].tzinfo is None


def test_coerce_non_object():
    assert coerce_row(["x"]) == (None, "malformed:not_an_object")


@pytest.mark.parametrize("patch,reason", [
    ({"pickup_at": "2026-02-01T00:10:00", "dropoff_at": "2026-02-01T00:20:00"}, "pickup_outside_month"),
    ({"dropoff_at": "2026-01-26T09:00:00"}, "dropoff_before_pickup"),
    ({"dropoff_at": "2026-01-28T10:00:00"}, "duration_over_24h"),
    ({"trip_distance": -1}, "distance_out_of_range"),
    ({"trip_distance": 269097.48}, "distance_out_of_range"),
    ({"fare_amount": -5}, "negative_amount"),
    ({"pu_location_id": 9999}, "unknown_location"),
    ({"do_location_id": 0}, "unknown_location"),
])
def test_rules_reject_with_reason(patch, reason):
    row, _ = coerce_row({**GOOD_ROW, **patch})
    good, rejected = apply_rules(rows_to_table([row, coerce_row(GOOD_ROW)[0]]), START, END)
    assert good.num_rows == 1 and rejected["reason"].to_pylist() == [reason]


def test_zero_distance_kept():
    row, _ = coerce_row({**GOOD_ROW, "trip_distance": 0})
    good, rejected = apply_rules(rows_to_table([row]), START, END)
    assert good.num_rows == 1 and rejected.num_rows == 0


