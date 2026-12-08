"""Pure data layer: queue message contract and the history/stream split."""
import json
from datetime import datetime

import pyarrow as pa
import pytest

from ingestion.data.message import PoisonMessage, decode_batch, encode_batch
from ingestion.data.split import initial_mask, stream_slice


def test_message_round_trip():
    body = encode_batch([{"a": 1}])
    assert decode_batch(body) == [{"a": 1}] and {"batch_id", "produced_at"} <= set(json.loads(body))


@pytest.mark.parametrize("body", ["{not json", '{"no_rows": []}', '{"rows": "x"}', "[1, 2]", "null"])
def test_undecodable_bodies_are_poison(body):
    with pytest.raises(PoisonMessage):
        decode_batch(body)


def test_split_at_cutoff():
    t = pa.table({"pickup_at": pa.array([datetime(2026, 1, 26), datetime(2026, 1, 24), datetime(2026, 1, 25)],
                                        pa.timestamp("us"))})
    cutoff = datetime(2026, 1, 25)
    assert initial_mask(t, cutoff).to_pylist() == [False, True, False]
    assert stream_slice(t, cutoff)["pickup_at"].to_pylist() == [datetime(2026, 1, 25), datetime(2026, 1, 26)]
