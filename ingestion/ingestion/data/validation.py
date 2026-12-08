"""Data-quality rules, shared by the initial loader and the stream worker.

Two stages:
1. `coerce_row` — per-row type coercion for untrusted stream JSON (missing/malformed fields → reject).
2. `apply_rules` — vectorized PyArrow business rules; the first failing rule is the reject reason.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc

from .schema import COLUMNS, to_json_safe

# TLC timestamps are naive NYC wall-clock time; we store them naive in that zone.
SOURCE_TZ = ZoneInfo("America/New_York")
MAX_LOCATION_ID = 265
MAX_DISTANCE_MILES = 1000
MAX_DURATION = timedelta(hours=24)


class RowError(ValueError):
    pass


def _coerce_value(value, typ: pa.DataType):
    if pa.types.is_timestamp(typ):
        if not isinstance(value, str):
            raise RowError("not an ISO timestamp")
        dt = datetime.fromisoformat(value)
        # Naive = already NYC local. With an offset (e.g. "Z"), convert to NYC local before dropping it.
        return dt.astimezone(SOURCE_TZ).replace(tzinfo=None) if dt.tzinfo else dt
    if pa.types.is_integer(typ):
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise RowError("not an integer")
        f = float(value)
        if not f.is_integer():
            raise RowError("not an integer")
        i = int(f)
        if not 0 <= i <= 2 ** typ.bit_width - 1:
            raise RowError("integer out of range")
        return i
    if pa.types.is_floating(typ):
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise RowError("not a number")
        f = float(value)
        if not math.isfinite(f):
            raise RowError("not finite")
        return f
    return str(value)


def coerce_row(raw) -> tuple[dict | None, str | None]:
    """Return (typed_row, None) or (None, reject_reason)."""
    if not isinstance(raw, dict):
        return None, "malformed:not_an_object"
    out = {}
    for name, typ, nullable in COLUMNS:
        value = raw.get(name)
        if value is None:
            if not nullable:
                return None, f"missing:{name}"
            out[name] = None
            continue
        try:
            out[name] = _coerce_value(value, typ)
        except (RowError, ValueError, TypeError):
            return None, f"malformed:{name}"
    return out, None


def _rules(t: pa.Table, start: datetime, end: datetime) -> list[tuple[str, pa.ChunkedArray]]:
    ts = pa.timestamp("us")
    pu, do = t["pickup_at"], t["dropoff_at"]
    dist, fare, total = t["trip_distance"], t["fare_amount"], t["total_amount"]
    pul, dol = t["pu_location_id"], t["do_location_id"]

    def out_of(col, lo, hi):
        return pc.or_(pc.less(col, lo), pc.greater(col, hi))

    return [
        ("pickup_outside_month", pc.or_(pc.less(pu, pa.scalar(start, ts)), pc.greater_equal(pu, pa.scalar(end, ts)))),
        ("dropoff_before_pickup", pc.less(do, pu)),
        ("duration_over_24h", pc.greater(pc.subtract(do, pu), pa.scalar(MAX_DURATION, pa.duration("us")))),
        ("distance_out_of_range", out_of(dist, 0, MAX_DISTANCE_MILES)),
        ("negative_amount", pc.or_(pc.less(fare, 0), pc.less(total, 0))),
        ("unknown_location", pc.or_(out_of(pul, 1, MAX_LOCATION_ID), out_of(dol, 1, MAX_LOCATION_ID))),
    ]


def apply_rules(t: pa.Table, start: datetime, end: datetime) -> tuple[pa.Table, pa.Table]:
    """Split into (good, rejected). `rejected` has an extra `reason` column (first failing rule)."""
    reason = pa.nulls(t.num_rows, pa.string())
    for name, failed in _rules(t, start, end):
        failed = pc.fill_null(failed, False)
        reason = pc.if_else(pc.and_(pc.is_null(reason), failed), pa.scalar(name), reason)
    bad = pc.is_valid(reason)
    good = t.filter(pc.invert(bad))
    rejected = t.filter(bad).append_column("reason", pc.filter(reason, bad))
    return good, rejected


def rejected_records(rejected: pa.Table, source: str) -> list[list]:
    """Rows for taxi.rejected_rows from a rejected table (with `reason` column)."""
    out = []
    for row in rejected.to_pylist():
        reason = row.pop("reason")
        out.append([source, reason, json.dumps(to_json_safe(row))])
    return out
