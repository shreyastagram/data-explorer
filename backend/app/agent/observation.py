"""What the model sees after a query: bounded size whatever the result."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

from ..core.config import settings
from .models import RunSql


@dataclass
class Query:
    """A successful query in this run (q1, q2, ...)."""
    id: str
    sql: str  # guardrail-validated
    plan: RunSql
    columns: list[str]
    rows: list[list]

    @property
    def truncated(self) -> bool:
        return len(self.rows) >= settings.max_rows


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.6g}"
    s = str(v)
    return s if len(s) <= 40 else s[:37] + "..."


def to_csv(columns: list[str], rows: list[list]) -> str:
    """Compact CSV: fewer tokens than JSON objects; numbers rounded, long strings clipped."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    w.writerows([_cell(v) for v in r] for r in rows)
    return buf.getvalue().rstrip("\n")


def observation(q: Query) -> str:
    k = settings.agent_observation_rows
    shown = f" (first {k})" if len(q.rows) > k else ""
    cap = ", hit the row limit" if q.truncated else ""
    # The explicit "Next:" line matters: without it small local models echo the result instead of calling a tool.
    return (f"{q.id} ok: {len(q.rows)} rows{shown}{cap}\n{to_csv(q.columns, q.rows[:k])}\n"
            f"Next: if this answers the question call final_answer with query_id {q.id}; "
            "otherwise call run_sql with a follow-up query.")


def normalize_sql(sql: str) -> str:
    """Key for the duplicate-query guard."""
    return re.sub(r"\s+", " ", sql).strip().rstrip(";").lower()
