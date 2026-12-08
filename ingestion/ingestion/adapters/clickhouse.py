"""ClickHouse: the client and every table the pipeline reads or writes.

Writes are idempotent: stream inserts carry `insert_deduplication_token` = SQS MessageId, and trips_raw /
rejected_rows are ReplacingMergeTree tables keyed by content, so replays collapse.
"""
from __future__ import annotations

import clickhouse_connect
import pyarrow as pa

from ..config import CONFIG


def ch_client():
    c = CONFIG.clickhouse
    return clickhouse_connect.get_client(host=c.host, port=c.port, username=c.user, password=c.password,
                                         database=c.database)


def _dedup(token: str | None) -> dict | None:
    return {"insert_deduplication_token": token} if token else None


# ---- writes -------------------------------------------------------------------------------------

def insert_trips(client, table: pa.Table, source: str, dedup_token: str | None = None) -> None:
    if table.num_rows == 0:
        return
    table = table.append_column("source", pa.array([source] * table.num_rows, pa.string()))
    client.insert_arrow("trips_raw", table, settings=_dedup(dedup_token))


def insert_rejected(client, records: list[list], dedup_token: str | None = None) -> None:
    """records: [source, reason, payload_json]."""
    if records:
        client.insert("rejected_rows", records, column_names=["source", "reason", "payload"],
                      settings=_dedup(dedup_token))


def insert_ingest_log(client, message_id: str, receive_count: int, rows_in: int, inserted: int, rejected: int) -> None:
    """One accounting row per processed message: rows_in = inserted + rejected."""
    client.insert("ingest_log", [[message_id, receive_count, rows_in, inserted, rejected]],
                  column_names=["message_id", "receive_count", "rows_in", "inserted", "rejected"],
                  settings=_dedup(message_id))


def insert_zones(client, rows: list[list]) -> None:
    client.insert("zones", rows, column_names=["location_id", "borough", "zone", "service_zone"])


def record_load(client, file: str, loaded: int, rejected: int) -> None:
    """Marker that the initial load of `file` finished (makes the loader a no-op on restart)."""
    client.insert("load_log", [[file, loaded, rejected]], column_names=["file", "rows_loaded", "rows_rejected"])


# ---- reads --------------------------------------------------------------------------------------

def zones_loaded(client) -> bool:
    return bool(client.command("SELECT count() FROM zones"))


def load_done(client, file: str) -> bool:
    return bool(client.command("SELECT count() FROM load_log WHERE file = {f:String}", parameters={"f": file}))
