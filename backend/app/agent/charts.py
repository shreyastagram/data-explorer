"""Turn the model's chart hints into a chart spec that is valid for the actual result columns."""
from __future__ import annotations

from .models import ChartArgs


def chart_spec(plan: ChartArgs, columns: list[str], rows: list[list]) -> dict:
    numeric = [c for i, c in enumerate(columns)
               if rows and all(isinstance(r[i], (int, float)) or r[i] is None for r in rows)]
    x = plan.x if plan.x in columns else next((c for c in columns if c not in numeric), columns[0] if columns else None)
    y = [c for c in plan.y if c in numeric and c != x] or [c for c in numeric if c != x][:3]
    kind = plan.chart_type if y and len(rows) > 1 else "table"
    return {"type": kind, "x": x, "y": y, "title": plan.title}
