"""Convert ClickHouse values to JSON-safe Python values."""
import math
from datetime import date, datetime
from decimal import Decimal


def jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, (int, float, str, bool)) or v is None:
        return v
    return str(v)


def jsonable_rows(rows: list[list]) -> list[list]:
    return [[jsonable(v) for v in r] for r in rows]
