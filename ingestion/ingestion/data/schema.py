"""Single source of truth for the trip schema (order matches taxi.trips_raw)."""
from __future__ import annotations

from datetime import datetime

import pyarrow as pa

# (column, arrow type, nullable)
COLUMNS: list[tuple[str, pa.DataType, bool]] = [
    ("vendor_id", pa.uint8(), False),
    ("pickup_at", pa.timestamp("us"), False),
    ("dropoff_at", pa.timestamp("us"), False),
    ("passenger_count", pa.uint8(), True),
    ("trip_distance", pa.float64(), False),
    ("ratecode_id", pa.uint8(), True),
    ("store_and_fwd_flag", pa.string(), True),
    ("pu_location_id", pa.uint16(), False),
    ("do_location_id", pa.uint16(), False),
    ("payment_type", pa.uint8(), False),
    ("fare_amount", pa.float64(), False),
    ("extra", pa.float64(), False),
    ("mta_tax", pa.float64(), False),
    ("tip_amount", pa.float64(), False),
    ("tolls_amount", pa.float64(), False),
    ("improvement_surcharge", pa.float64(), False),
    ("total_amount", pa.float64(), False),
    ("congestion_surcharge", pa.float64(), True),
    ("airport_fee", pa.float64(), True),
    ("cbd_congestion_fee", pa.float64(), True),
]
SCHEMA = pa.schema([pa.field(n, t, nullable) for n, t, nullable in COLUMNS])
COLUMN_NAMES = [n for n, _, _ in COLUMNS]

# TLC parquet column names → our names.
PARQUET_RENAME = {
    "VendorID": "vendor_id",
    "tpep_pickup_datetime": "pickup_at",
    "tpep_dropoff_datetime": "dropoff_at",
    "RatecodeID": "ratecode_id",
    "PULocationID": "pu_location_id",
    "DOLocationID": "do_location_id",
    "Airport_fee": "airport_fee",
}


def normalize_parquet(table: pa.Table) -> pa.Table:
    """Rename TLC columns and cast to our schema."""
    table = table.rename_columns([PARQUET_RENAME.get(c, c) for c in table.column_names])
    return table.select(COLUMN_NAMES).cast(SCHEMA)


def rows_to_table(rows: list[dict]) -> pa.Table:
    return pa.Table.from_pylist(rows, schema=SCHEMA)


def to_json_safe(row: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row.items()}
