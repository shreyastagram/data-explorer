from __future__ import annotations

import argparse
from dataclasses import dataclass


@dataclass(frozen=True)
class ReplayOptions:
    rate: float = 500  # rows per second
    batch_size: int = 50  # rows per SQS message
    limit: int | None = None
    offset: int = 0
    dup_rate: float = 0.02  # P(a row is re-sent in a later batch)
    resend_rate: float = 0.01  # P(a whole batch is sent twice)
    malformed_rate: float = 0.01  # P(a row is corrupted)
    poison_every: int = 0  # undecodable message every N batches (0 = off)
    seed: int = 42


def parse_args(argv: list[str] | None = None) -> ReplayOptions:
    p = argparse.ArgumentParser(description="Replay the stream slice to SQS with injected faults.")
    p.add_argument("--rate", type=float, default=500, help="rows per second")
    p.add_argument("--batch-size", type=int, default=50, help="rows per SQS message")
    p.add_argument("--limit", type=int, default=None, help="stop after N source rows")
    p.add_argument("--offset", type=int, default=0, help="skip first N source rows")
    p.add_argument("--dup-rate", type=float, default=0.02, help="P(a row is re-sent in a later batch)")
    p.add_argument("--resend-rate", type=float, default=0.01, help="P(a whole batch is sent twice)")
    p.add_argument("--malformed-rate", type=float, default=0.01, help="P(a row is corrupted)")
    p.add_argument("--poison-every", type=int, default=0, help="send an undecodable message every N batches (0=off)")
    p.add_argument("--seed", type=int, default=42)
    return ReplayOptions(**vars(p.parse_args(argv)))
