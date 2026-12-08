import logging

from ..adapters.sqs import Queue
from ..config import CONFIG, setup_logging

log = logging.getLogger("redrive")


def redrive(src: Queue, dst: Queue) -> int:
    """Move every message from `src` to `dst`; returns how many moved."""
    moved = 0
    while msgs := src.receive(max_messages=10, wait_s=1):
        for m in msgs:
            dst.send(m["Body"])
            src.delete(m["ReceiptHandle"])
            moved += 1
    return moved


def main() -> None:
    dlq = Queue.named(CONFIG.queue.dlq_name)
    log.info("redrove %d messages", redrive(dlq, Queue.named(CONFIG.queue.name, dlq.sqs)))


if __name__ == "__main__":
    setup_logging()
    main()
