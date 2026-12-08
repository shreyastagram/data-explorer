from __future__ import annotations

import logging
from typing import Literal

from ..config import CONFIG
from ..data.message import PoisonMessage, decode_batch
from .processor import process_rows

log = logging.getLogger("worker")
Outcome = Literal["ok", "failed", "poison"]


def visibility_backoff(receive_count: int) -> int:
    """Seconds until a failed message is retried: doubles per receive, capped."""
    w = CONFIG.worker
    return min(w.visibility_base_s * 2 ** (receive_count - 1), w.visibility_max_s)


def handle(queue, client, msg: dict) -> Outcome:
    """Process one SQS message. `queue` needs delete(receipt) and retry_after(receipt, seconds)."""
    receive_count = int(msg.get("Attributes", {}).get("ApproximateReceiveCount", "1"))
    receipt, message_id = msg["ReceiptHandle"], msg["MessageId"]
    try:
        result = process_rows(client, decode_batch(msg["Body"]), token=message_id, receive_count=receive_count)
    except PoisonMessage as e:
        # Retrying won't help: make it visible now so it reaches maxReceiveCount and SQS moves it to the DLQ.
        log.error("poison message %s (receive #%d): %s", message_id, receive_count, e)
        queue.retry_after(receipt, 0)
        return "poison"
    except Exception as e:  # noqa: BLE001 - DB/network still failing after in-process retries
        timeout = visibility_backoff(receive_count)
        log.error("message %s failed after retries (receive #%d): %s; visible again in %ds",
                  message_id, receive_count, e, timeout)
        queue.retry_after(receipt, timeout)
        return "failed"
    queue.delete(receipt)
    log.debug("message %s: inserted=%d rejected=%d", message_id, result.inserted, result.rejected)
    return "ok"
