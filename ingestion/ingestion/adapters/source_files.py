"""Source files: download once into DATA_DIR, read into Arrow normalized to our schema."""
from __future__ import annotations

import logging
import os
import urllib.request

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from ..config import CONFIG
from ..data.schema import normalize_parquet

log = logging.getLogger("source")


def download(url: str) -> str:
    """Local path of `url` in DATA_DIR; downloads atomically on first use."""
    os.makedirs(CONFIG.source.data_dir, exist_ok=True)
    path = os.path.join(CONFIG.source.data_dir, url.rsplit("/", 1)[-1])
    if not os.path.exists(path):
        log.info("downloading %s", url)
        urllib.request.urlretrieve(url, path + ".part")
        os.replace(path + ".part", path)
    return path


def trips_path() -> str:
    return download(CONFIG.source.trips_url)


def read_trips() -> pa.Table:
    """The whole month, normalized."""
    return normalize_parquet(pq.read_table(trips_path()))


def iter_trip_batches(batch_size: int):
    """The month in normalized chunks (bounded memory for the bulk load)."""
    for batch in pq.ParquetFile(trips_path()).iter_batches(batch_size=batch_size):
        yield normalize_parquet(pa.Table.from_batches([batch]))


def read_zones() -> list[list]:
    """[location_id, borough, zone, service_zone] rows from the zone lookup CSV."""
    t = pacsv.read_csv(download(CONFIG.source.zones_url))
    return [[r["LocationID"], r["Borough"] or "", r["Zone"] or "", r["service_zone"] or ""] for r in t.to_pylist()]
