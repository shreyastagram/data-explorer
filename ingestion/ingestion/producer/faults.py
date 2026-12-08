"""Fault injection. One seeded RNG drives every decision, in a fixed order, so runs are reproducible.

Faults only ever add traffic: every source row is still delivered intact, so analytics match the source.
"""
from __future__ import annotations

import random

POISON_BODY = "{this is not json"
CORRUPTIONS = ["bad_number", "missing_pickup", "bad_date", "bad_location", "negative_distance"]


def corrupt(row: dict, rng: random.Random) -> dict:
    """A copy of `row` with one field broken so the worker must reject it (see data/validation.py)."""
    row = dict(row)
    kind = rng.choice(CORRUPTIONS)
    if kind == "bad_number":
        row["fare_amount"] = "N/A"  # → malformed:fare_amount
    elif kind == "missing_pickup":
        row.pop("pickup_at", None)  # → missing:pickup_at
    elif kind == "bad_date":
        row["pickup_at"] = "not-a-date"  # → malformed:pickup_at
    elif kind == "bad_location":
        row["pu_location_id"] = 9999  # → unknown_location
    else:
        row["trip_distance"] = -3.2  # → distance_out_of_range
    return row


class FaultInjector:
    def __init__(self, seed: int, malformed_rate: float, dup_rate: float, resend_rate: float, poison_every: int):
        self.rng = random.Random(seed)
        self.malformed_rate, self.dup_rate = malformed_rate, dup_rate
        self.resend_rate, self.poison_every = resend_rate, poison_every

    def row(self, row: dict) -> tuple[str | None, dict | None]:
        """(fault, corrupted copy) for one source row. The original row is always sent unchanged.

        fault: None | "malformed" (also send the corrupted copy, in a separate message) |
        "dup" (also re-send the original in a later batch).
        """
        if self.rng.random() < self.malformed_rate:
            return "malformed", corrupt(row, self.rng)
        if self.rng.random() < self.dup_rate:
            return "dup", None
        return None, None

    def resend_batch(self) -> bool:
        """Simulate an at-least-once producer that sends the same message twice."""
        return self.rng.random() < self.resend_rate

    def poison_after(self, messages_sent: int) -> bool:
        return bool(self.poison_every) and messages_sent % self.poison_every == 0
