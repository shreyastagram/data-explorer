from __future__ import annotations

import json
from dataclasses import dataclass

from ..adapters.clickhouse import insert_ingest_log, insert_rejected, insert_trips
from ..config import CONFIG
from ..data.schema import rows_to_table
from ..data.validation import apply_rules, coerce_row, rejected_records
from ..utils.retry import with_retry

MAX_PAYLOAD_CHARS = 4000  # cap stored payload of rows that failed type coercion


@dataclass(frozen=True)
class Processed:
    inserted: int
    rejected: int


def validate(raw_rows: list) -> tuple:
    """Untrusted rows → (good Arrow table, rejected_rows records)."""
    start, end = CONFIG.source.window
    typed, records = [], []
    for raw in raw_rows:
        row, reason = coerce_row(raw)
        if row is None:
            records.append(["stream", reason, json.dumps(raw, default=str)[:MAX_PAYLOAD_CHARS]])
        else:
            typed.append(row)
    good, rejected = apply_rules(rows_to_table(typed), start, end)
    return good, records + rejected_records(rejected, "stream")


def process_rows(client, raw_rows: list, token: str, receive_count: int = 1) -> Processed:
    """Validate and store one message's rows. All three inserts share the dedup token, so a retry is a no-op."""
    good, records = validate(raw_rows)

    def write():
        insert_trips(client, good, source="stream", dedup_token=token)
        insert_rejected(client, records, dedup_token=token)
        insert_ingest_log(client, token, receive_count, len(raw_rows), good.num_rows, len(records))

    with_retry(write)
    return Processed(good.num_rows, len(records))
