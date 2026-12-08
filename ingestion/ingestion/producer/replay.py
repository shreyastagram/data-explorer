"""Turn source rows into paced SQS messages, applying the injected faults."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable

from ..data.message import encode_batch
from .faults import POISON_BODY, FaultInjector
from .options import ReplayOptions

log = logging.getLogger("producer")


def replay(rows: Iterable[dict], opts: ReplayOptions, send: Callable[[str], None],
           sleep: Callable[[float], None] = time.sleep) -> dict:
    """Send `rows` in batches of `opts.batch_size` at `opts.rate` rows/s. Returns counters.

    A duplicated row is sent in its own batch and again in the next one (cross-batch duplicate).
    A corrupted copy of a row is sent in an extra message right after the batch holding the original,
    so bad data is added on top of the source, never instead of it.
    """
    faults = FaultInjector(opts.seed, opts.malformed_rate, opts.dup_rate, opts.resend_rate, opts.poison_every)
    stats = {"rows": 0, "messages": 0, "dups": 0, "resends": 0, "malformed": 0, "corrupt_messages": 0, "poison": 0}
    batch: list[dict] = []
    pending_dups: list[dict] = []  # chosen during this batch
    carry: list[dict] = []  # re-sent in the next batch
    corrupted: list[dict] = []  # bad copies of rows in this batch, sent as their own message
    t0 = time.monotonic()

    def send_counted(body: str) -> None:
        send(body)
        stats["messages"] += 1

    def flush() -> None:
        nonlocal batch, pending_dups, carry, corrupted
        rows_out, bad = batch + carry, corrupted
        carry, pending_dups, batch, corrupted = pending_dups, [], [], []
        body = encode_batch(rows_out)
        send_counted(body)
        if faults.resend_batch():
            send_counted(body)
            stats["resends"] += 1
        if bad:
            send_counted(encode_batch(bad))
            stats["corrupt_messages"] += 1
        if faults.poison_after(stats["messages"]):
            send_counted(POISON_BODY)
            stats["poison"] += 1
        ahead = stats["rows"] / opts.rate - (time.monotonic() - t0)  # pace to the target rate
        if ahead > 0:
            sleep(ahead)
        if stats["messages"] % 100 == 0:
            log.info("%s", stats)

    for row in rows:
        stats["rows"] += 1
        fault, copy = faults.row(row)
        if fault == "malformed":
            corrupted.append(copy)
            stats["malformed"] += 1
        elif fault == "dup":
            pending_dups.append(row)
            stats["dups"] += 1
        batch.append(row)
        if len(batch) >= opts.batch_size:
            flush()
    if batch or pending_dups or corrupted:
        flush()
    if carry:
        flush()
    log.info("done %s in %.1fs", stats, time.monotonic() - t0)
    return stats
