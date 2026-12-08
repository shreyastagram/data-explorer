"""Compare expected vs actual and render the reconciliation report. Pure: no I/O."""
from __future__ import annotations

from datetime import datetime

from .actual import Actual
from .expected import Expected


def check(ok: bool) -> str:
    return "OK" if ok else "MISMATCH"


def render(src: Expected, act: Actual, file: str, cutoff: datetime) -> str:
    a_init, a_stream = act.accepted.get("initial", 0), act.accepted.get("stream", 0)
    r_init, r_stream = act.rejected.get("initial", 0), act.rejected.get("stream", 0)
    injected = r_stream - src.stream_rejected  # rejected rows the source doesn't explain = producer's corrupted copies
    complete = a_stream >= src.stream_valid_distinct
    stream_state = (check(a_stream == src.stream_valid_distinct) if complete
                    else f"in progress: {src.stream_valid_distinct - a_stream:,} to go")
    evidence = ("clean (no integration-test writes recorded)" if not act.test_runs else
                f"NOT CLEAN: {act.test_runs:,} integration-test session(s) wrote to this database; counts include test "
                "rows, so this is not evidence (re-run on a fresh volume)")

    out = f"""EVIDENCE  {evidence}

SOURCE  {file}: {src.rows:,} rows
  initial slice (pickup < {cutoff:%Y-%m-%d}): {src.initial:,}   stream slice: {src.stream:,}
  valid after rules: {src.valid:,}   distinct valid trips: {src.valid_distinct:,} \
({src.valid - src.valid_distinct:,} exact duplicate rows in the source)

INITIAL LOAD (load_log)
  loaded {act.loaded:,} + rejected {act.load_rejected:,} = {act.loaded + act.load_rejected:,}  vs slice {src.initial:,}  \
[{check(act.loaded + act.load_rejected == src.initial)}]
  unique trips stored: {a_init:,} vs loaded {act.loaded:,}  [{check(a_init == act.loaded)}]
  unique rejected rows stored: {r_init:,} vs {act.load_rejected:,}  [{check(r_init == act.load_rejected)}]

STREAM (ingest_log: {act.messages:,} messages)
  rows received {act.rows_in:,} = inserted {act.inserted:,} + rejected {act.stream_rejected:,}  \
[{check(act.rows_in == act.inserted + act.stream_rejected)}]   (includes producer duplicates, resends, corrupted copies)
  unique trips stored: {a_stream:,} vs valid stream trips in the source {src.stream_valid_distinct:,}  [{stream_state}]
  duplicate rows collapsed: {act.inserted - a_stream:,}   repeated rejects collapsed: {act.stream_rejected - r_stream:,}
  unique rejected rows: {r_stream:,} = explained by the source {src.stream_rejected:,} + corrupted copies injected by \
the producer {injected:,}{'' if not complete else f'  [{check(injected >= 0)}]'}

QUARANTINE
  dead-letter queue: {act.dlq:,} messages (undecodable bodies; rows unknown)
  main queue backlog: {act.backlog:,} messages

TOTAL
  unique trips in `trips`: {act.total:,}"""
    if complete:
        out += (f"\n  expected: {src.valid_distinct:,} distinct valid source trips (corrupted copies add rejects, never "
                f"replace trips)  [{check(act.total == src.valid_distinct)}]")
    else:
        out += "\n  stream not finished: the full-file check runs once every valid stream trip has been stored"
    return out
