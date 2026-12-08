from __future__ import annotations

import logging
import signal
import time

from ..adapters.clickhouse import ch_client
from ..adapters.sqs import Queue
from ..config import CONFIG
from ..utils.retry import with_retry
from .handler import handle

log = logging.getLogger("worker")
STARTUP_ATTEMPTS, STARTUP_BACKOFF_S = 10, 1  # wait for SQS/ClickHouse to come up
LOG_EVERY = 100


def consume() -> None:
    """Long-poll the queue until SIGTERM/SIGINT; each message goes through `handle`."""
    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    queue = with_retry(lambda: Queue.named(CONFIG.queue.name), attempts=STARTUP_ATTEMPTS, base=STARTUP_BACKOFF_S)
    client = with_retry(ch_client, attempts=STARTUP_ATTEMPTS, base=STARTUP_BACKOFF_S)
    log.info("worker consuming %s", queue.url)
    counts = {"ok": 0, "failed": 0, "poison": 0}
    while running:
        try:
            msgs = queue.receive(CONFIG.worker.receive_batch, CONFIG.worker.receive_wait_s)
        except Exception as e:  # noqa: BLE001
            log.error("receive failed: %s", e)
            time.sleep(2)
            continue
        for msg in msgs:
            counts[handle(queue, client, msg)] += 1
        if msgs and sum(counts.values()) % LOG_EVERY < len(msgs):
            log.info("messages %s", counts)
    log.info("worker stopped %s", counts)
