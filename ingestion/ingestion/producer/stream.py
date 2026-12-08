import logging
from collections.abc import Iterator

from ..adapters.source_files import read_trips
from ..config import CONFIG
from ..data.schema import to_json_safe
from ..data.split import stream_slice

log = logging.getLogger("producer")


def stream_rows(limit: int | None, offset: int) -> Iterator[dict]:
    """JSON-safe rows of the stream slice in pickup order, optionally windowed by offset/limit."""
    t = stream_slice(read_trips(), CONFIG.source.initial_cutoff).slice(offset, limit)
    log.info("streaming %d rows", t.num_rows)
    for batch in t.to_batches(max_chunksize=10_000):
        yield from (to_json_safe(row) for row in batch.to_pylist())
