from __future__ import annotations

from dataclasses import dataclass

import pyarrow as pa
import pyarrow.compute as pc

from ..adapters.source_files import read_trips
from ..config import CONFIG
from ..data.schema import COLUMN_NAMES
from ..data.split import initial_mask
from ..data.validation import apply_rules


@dataclass(frozen=True)
class Expected:
    rows: int
    initial: int
    stream: int
    valid: int
    valid_distinct: int
    stream_valid_distinct: int  # trips the stream must store (the producer never drops a source row)
    stream_rejected: int  # rejects the source itself explains in the stream slice


def _distinct(t: pa.Table) -> int:
    return t.group_by(COLUMN_NAMES).aggregate([]).num_rows


def expected_from_source() -> Expected:
    start, end = CONFIG.source.window
    t = read_trips()
    initial = initial_mask(t, CONFIG.source.initial_cutoff)
    good, _ = apply_rules(t, start, end)
    stream = t.filter(pc.invert(initial))
    stream_good, stream_rejected = apply_rules(stream, start, end)
    return Expected(rows=t.num_rows, initial=pc.sum(initial).as_py(), stream=stream.num_rows, valid=good.num_rows,
                    valid_distinct=_distinct(good), stream_valid_distinct=_distinct(stream_good),
                    stream_rejected=stream_rejected.num_rows)
