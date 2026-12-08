import logging
import os
import time

from ..adapters.clickhouse import insert_rejected, insert_trips, load_done, record_load
from ..adapters.source_files import iter_trip_batches, trips_path
from ..config import CONFIG
from ..data.split import initial_mask
from ..data.validation import apply_rules, rejected_records

log = logging.getLogger("loader")
CHUNK_ROWS = 250_000


def load_trips(client) -> None:
    """Validate and insert the initial slice chunk by chunk, then write the load_log marker."""
    file = os.path.basename(trips_path())
    if load_done(client, file):
        log.info("initial load already done for %s, skipping", file)
        return
    start, end = CONFIG.source.window
    loaded = rejected_n = 0
    t0 = time.monotonic()
    for t in iter_trip_batches(CHUNK_ROWS):
        t = t.filter(initial_mask(t, CONFIG.source.initial_cutoff))  # the rest is replayed by the producer
        good, rejected = apply_rules(t, start, end)
        insert_trips(client, good, source="initial")
        insert_rejected(client, rejected_records(rejected, "initial"))
        loaded += good.num_rows
        rejected_n += rejected.num_rows
        log.info("loaded=%d rejected=%d", loaded, rejected_n)
    record_load(client, file, loaded, rejected_n)
    log.info("initial load done: %d rows, %d rejected in %.1fs", loaded, rejected_n, time.monotonic() - t0)
