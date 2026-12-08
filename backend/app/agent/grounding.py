"""Check that numbers in a written answer come from the query results (no invented or mentally computed figures).

Used after the answer streams (an `activity` "check" event; the UI warns about any number not found) and by the
evaluation script. Lenient on purpose: rounding, thousands separators, $ and % (as 0-100 or 0-1) all match.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

NUMBER = re.compile(r"(?<![\w.])\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?%?")


def result_numbers(rows: Iterable[Iterable]) -> list[float]:
    return [float(c) for r in rows for c in r if isinstance(c, int | float) and not isinstance(c, bool)]


def unverified_numbers(text: str, numbers: list[float]) -> list[str]:
    """Numbers in `text` that match no value in `numbers`. Integers up to 31 (days, hours, "top 10") and the
    year are skipped: they come from the question or the labels, not from computed values."""
    out = []
    for m in NUMBER.finditer(text):
        token = m.group(0)
        v = float((m.group(1) + (m.group(2) or "")).replace(",", ""))
        if (v <= 31 and not m.group(2)) or v == 2026:
            continue
        candidates = [v, v / 100] if token.endswith("%") else [v]
        if not any(abs(abs(n) - c) <= max(0.0051 * abs(n), 0.51 if c >= 100 else 0.0051)
                   or round(abs(n) * 100, 1) == c for n in numbers for c in candidates):
            out.append(token)
    return out
