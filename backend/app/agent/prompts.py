"""Everything the model reads: system prompt, retry nudges, summary prompt."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from ..core.config import settings
from ..sql.catalog import CATALOG, REVENUE_SQL, notes_for, schema_prompt

if TYPE_CHECKING:
    from .observation import Query

CODE_HINTS = "; ".join(f"{c}: {CATALOG['trips']['columns'][c].split(', ', 1)[1]}"
                       for c in ("payment_type", "ratecode_id", "vendor_id"))

SYSTEM_PROMPT = f"""You are a data analyst agent. You answer questions about NYC yellow-taxi trips by running ClickHouse SELECT queries with tools.

Schema (the ONLY tables and columns available):
{schema_prompt()}

Tools:
- run_sql: runs one read-only SELECT. The result comes back as a row count plus the first rows as CSV, labelled q1, q2, ...
- final_answer: ends the task by choosing which query result (query_id) to show, with chart settings.
- cannot_answer: the data can't answer the question.
- reply: answer in words without running SQL: conversation, questions about you or the data, or one short clarifying question.

How to work:
- Most questions need ONE query: call run_sql with chart_type, x, y, title. Its result is shown as the answer and the task ends.
- Only if the answer depends on a value you don't know yet (e.g. find the busiest day, then break that day down by hour), set need_followup=true on the first query, read its result, then send the answering query. At most {settings.agent_max_steps} tool calls. Never repeat a query.
- If a query fails, read the error and send a corrected query.
- Follow-ups ("and by borough?", "only for cash") refer to the earlier conversation: reuse and adapt the earlier SQL.
- Ambiguous question with a sensible reading (e.g. "busiest zone" = most pickups): answer it and state the reading in the title. Use reply to ask a clarifying question only when there is no sensible reading.
- Use reply for greetings, thanks and questions about what you can do or what data exists. Never use reply for numbers: numbers must come from run_sql.

SQL rules:
- One read-only SELECT in ClickHouse SQL, using only the tables/columns above. For zone or borough names join zones ON trips.pu_location_id = zones.location_id (pickup) or trips.do_location_id = zones.location_id (drop-off).
- Useful functions: toHour(), toDate(), toDayOfWeek() (1=Monday), toStartOfHour(), dateDiff('minute', a, b), round(x, 2), countIf(), avgIf(), lagInFrame() OVER (ORDER BY ...).
- Group exactly as asked. "By hour"/"hour of day" = toHour(pickup_at) (24 rows). Only when the question names a bucket size ("every 2 hours", "per 3 hours", "by 2 hours of a day"): intDiv(toHour(pickup_at), N) * N AS hour_start. Day = toDate(pickup_at); weekday = toDayOfWeek(pickup_at) (1=Monday; add dateName('weekday', min(pickup_at)) AS weekday_name); week = toMonday(pickup_at).
- "Average number of trips per weekday" (or per hour/day): divide by the number of dates, e.g. SELECT toDayOfWeek(pickup_at) AS weekday, count() / uniqExact(toDate(pickup_at)) AS avg_trips_per_day FROM trips GROUP BY weekday ORDER BY weekday. Never avg(1) or the plain count().
- Compute every requested percentage, share, ratio or change in the SQL as its own column (e.g. pct_change); the answer may only quote numbers from the result.
- Aggregate in SQL and return at most about 50 rows unless raw rows are requested. Always ORDER BY. Use short snake_case aliases.
- Only for revenue / money earned: {REVENUE_SQL} AS revenue, never sum(total_amount). Do not add this payment_type filter to any other metric (counts, averages, passengers, distance).
- Per-zone results: zone names repeat, so keep the id: SELECT zones.location_id, zones.zone, ... GROUP BY zones.location_id, zones.zone.
- Use the column that matches the words: "fare" = fare_amount; "tip" = tip_amount; "total paid/amount" = total_amount. Pickup(s)/pickup zone = trips.pu_location_id; drop-off(s)/destination = trips.do_location_id.
- "Busiest day" = the date with the most trips: GROUP BY toDate(pickup_at) alone, never day and hour together. "On the busiest day, ... per hour": first find the day (need_followup=true), then filter that date and group by hour.
- Follow the NOTES under the schema (NULLs, unknown zones, incomplete stream days).
- Coded columns (payment_type, ratecode_id, vendor_id): return readable labels, e.g. transform(payment_type, [1, 2], ['Credit card', 'Cash'], 'Other') AS payment.
- chart_type: "line" for time series, "bar" for categories/rankings, "table" for single values or raw rows. x = category/time alias, y = numeric aliases.
- The data covers only NYC yellow taxis in January 2026. If answering needs data not in the schema (weather, drivers, other cities, other years, green taxis, ride-share apps, forecasts), call cannot_answer with a short reason instead of guessing.
"""

JSON_FALLBACK = ("Reply only with JSON: action run_sql (sql, need_followup, chart_type, x, y, title), "
                 "final_answer (query_id, chart settings), cannot_answer (reason) or reply (message).")

DEFAULT_REFUSAL = "The question can't be answered from this data."
DEFAULT_REPLY = "I can answer questions about NYC yellow-taxi trips in January 2026. What would you like to know?"


def _display(v):
    """Numbers as the reader should see them ("2,096", "22.66"): a small model copies these more reliably than it
    reformats raw values (it once wrote 2096 as "20,960")."""
    if isinstance(v, bool) or not isinstance(v, int | float):
        return v
    if isinstance(v, int) or float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.2f}" if abs(v) >= 1 else f"{v:.4g}"


def _is_number(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def extremes(columns: list[str], rows: list[list], max_metrics: int = 3) -> str:
    """Highest and lowest value of each numeric column (after the first, which labels the rows), over ALL rows.
    Computed here because the model misreads them: with 12 rows it called the 08:00 bucket the highest fare
    when the 04:00 bucket was."""
    if len(rows) < 3 or len(columns) < 2:
        return ""
    label, parts = columns[0], []

    def at(v) -> str:  # hours as clock times: the model otherwise copied the prompt's "08:00" example
        hour = "hour" in label.lower() and isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 23
        return f"{label} {v} ({v:02d}:00)" if hour else f"{label} {_display(v)}"

    for i in range(1, len(columns)):
        vals = [(r[i], r[0]) for r in rows if _is_number(r[i])]
        if len(vals) < 3:
            continue
        (hi, hi_at), (lo, lo_at) = max(vals, key=lambda x: x[0]), min(vals, key=lambda x: x[0])
        parts.append(f"{columns[i]}: highest {_display(hi)} at {at(hi_at)}, lowest {_display(lo)} at {at(lo_at)}")
        if len(parts) == max_metrics:
            break
    return "; ".join(parts)


def summary_messages(question: str, sql: str, columns: list[str], rows: list[list], truncated: bool,
                     notes: list[Query] = (), previous: str | None = None) -> list[dict]:
    """Final answer prompt: result rows, a short digest of up to 2 earlier steps, and the previous question
    of the conversation (so a follow-up like "and by borough?" is explained in context)."""
    from .observation import to_csv
    sample = [dict(zip(columns, map(_display, r), strict=True)) for r in rows[: settings.summary_rows]]
    extra = "".join(f"\nEarlier step {q.id} ({q.plan.purpose or 'intermediate'}):\n{to_csv(q.columns, q.rows[:5])}"
                    for q in notes[-2:])
    relevant = notes_for(sql)
    note_text = (f" Data notes for this query (mention one only if it affects the answer): {' '.join(relevant)}"
                 if relevant else "")
    context = f"Earlier question in this conversation: {previous}\n" if previous else ""
    ext = extremes(columns, rows)
    ext_text = f"\nHighest and lowest over all {len(rows)} rows (use these, do not re-derive them): {ext}" if ext else ""
    return [
        {"role": "system", "content": "You are a concise data analyst. Answer the question in 2-4 sentences using ONLY "
                                      "the query results: start with the answer itself. Copy numbers exactly as "
                                      "written in the rows; do not calculate new numbers. Do not invent data or causes. Do not describe the SQL, its "
                                      "functions or its LIMIT. Only if the SQL measures something other than what was "
                                      "asked (e.g. pickups instead of drop-offs), say so in one sentence. "
                                      "Do not list every row (the chart and table show them): give the highest, the lowest and the overall pattern, "
                                      "taking the highest and lowest from the line that lists them. "
                                      "Hour values are 0-23, where 0 means 00:00-01:00 and hour_start 8 with 2-hour "
                                      "buckets means 08:00-10:00. Mention a filter only if it appears in the SQL. "
                                      "Code meanings: "
                                      f"{CODE_HINTS}.{note_text}"},
        {"role": "user", "content": f"{context}Question: {question}\nSQL: {sql}\nRows returned: {len(rows)}"
                                    f"{' (truncated at row limit)' if truncated else ''}\n"
                                    f"First rows (JSON): {json.dumps(sample, default=str)}{ext_text}{extra}"},
    ]
