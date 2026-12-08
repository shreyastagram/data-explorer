import sys

from ..adapters.sqs import Queue
from ..config import CONFIG, setup_logging
from .options import parse_args
from .replay import replay
from .stream import stream_rows


def main(argv: list[str] | None = None) -> None:
    opts = parse_args(argv)
    queue = Queue.named(CONFIG.queue.name)
    replay(stream_rows(opts.limit, opts.offset), opts, send=queue.send)


if __name__ == "__main__":
    setup_logging()
    main(sys.argv[1:])
