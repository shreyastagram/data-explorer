"""How the month is divided: rows before the cutoff are bulk-loaded, the rest is replayed as the live stream."""
from __future__ import annotations

from datetime import datetime

import pyarrow as pa
import pyarrow.compute as pc


def initial_mask(t: pa.Table, cutoff: datetime) -> pa.ChunkedArray:
    """True for rows in the initial (history) slice: pickup < cutoff."""
    return pc.less(t["pickup_at"], pa.scalar(cutoff, pa.timestamp("us")))


def stream_slice(t: pa.Table, cutoff: datetime) -> pa.Table:
    """Rows the producer replays, in pickup order."""
    return t.filter(pc.invert(initial_mask(t, cutoff))).sort_by("pickup_at")
