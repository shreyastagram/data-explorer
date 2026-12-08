"""Producer: reproducible message stream, originals always delivered, every injected fault rejected, pacing."""
import json
import pathlib
import random

import pytest

from ingestion.config import month_window
from ingestion.data.schema import rows_to_table
from ingestion.data.validation import apply_rules, coerce_row
from ingestion.producer.faults import CORRUPTIONS, POISON_BODY, corrupt
from ingestion.producer.options import ReplayOptions, parse_args
from ingestion.producer.replay import replay
from support.samples import GOOD

ROWS = [{"vendor_id": 2, "pickup_at": f"2026-01-26T10:{i // 60:02d}:{i % 60:02d}", "fare_amount": float(i),
         "pu_location_id": 100 + i % 50, "trip_distance": 1.5} for i in range(400)]
SNAPSHOT = pathlib.Path(__file__).parent / "fixtures" / "producer_seed7.json"


def _rows(body: str) -> dict:
    try:
        return {"rows": json.loads(body)["rows"]}
    except json.JSONDecodeError:
        return {"raw": body}


def test_same_seed_sends_exactly_the_recorded_messages():
    """Regression lock: rows, duplicates, resends, corrupted copies and poison bodies in a fixed order.

    Re-recorded on 2026-12-08 when corrupted rows became extra copies instead of replacing the original
    (same 43 corruptions, same order, same 28 poison bodies as the previous recording; see BUILD_PLAN)."""
    sent = []
    opts = parse_args(["--rate", "1e9", "--batch-size", "7", "--dup-rate", "0.2", "--resend-rate", "0.2",
                       "--malformed-rate", "0.1", "--poison-every", "3", "--seed", "7"])
    stats = replay(iter([dict(r) for r in ROWS]), opts, send=sent.append, sleep=lambda s: None)
    assert [_rows(b) for b in sent] == json.loads(SNAPSHOT.read_text())
    assert stats == {"rows": 400, "messages": 131, "dups": 82, "resends": 14, "malformed": 43, "corrupt_messages": 30,
                     "poison": 28}


def _faulty_run():
    sent = []
    opts = ReplayOptions(rate=1e9, batch_size=7, dup_rate=0.2, resend_rate=0.2, malformed_rate=0.3, poison_every=3,
                         seed=11)
    stats = replay(iter([dict(r) for r in ROWS]), opts, send=sent.append, sleep=lambda s: None)
    return [json.loads(b)["rows"] for b in sent if b != POISON_BODY], stats


def _key(row):
    return json.dumps(row, sort_keys=True)


def test_every_source_row_is_delivered_unchanged_despite_faults():
    """Faults add traffic; they never replace a real trip (analytics must equal the source)."""
    messages, stats = _faulty_run()
    delivered = {_key(r) for rows in messages for r in rows}
    assert stats["malformed"] > 50
    assert {_key(r) for r in ROWS} <= delivered


def test_corrupted_copies_travel_in_their_own_messages_and_are_all_rejected():
    messages, stats = _faulty_run()
    source = {_key(r) for r in ROWS}
    bad_msgs = [rows for rows in messages if not any(_key(r) in source for r in rows)]
    assert all(_key(r) in source for rows in messages if rows not in bad_msgs for r in rows)  # no mixing
    copies = [r for rows in bad_msgs for r in rows]
    assert len(bad_msgs) == stats["corrupt_messages"] and len(copies) == stats["malformed"]
    for raw in copies:
        row, reason = coerce_row(raw)
        if row is not None:
            good, _ = apply_rules(rows_to_table([row]), *month_window("2026-01"))
            assert good.num_rows == 0, raw


def test_clean_replay_sends_each_row_once_in_order():
    sent = []
    replay(iter(ROWS[:10]), ReplayOptions(rate=1e9, batch_size=4, dup_rate=0, resend_rate=0, malformed_rate=0),
           send=sent.append, sleep=lambda s: None)
    assert [len(json.loads(b)["rows"]) for b in sent] == [4, 4, 2]
    assert [r["fare_amount"] for b in sent for r in json.loads(b)["rows"]] == [r["fare_amount"] for r in ROWS[:10]]


def test_poison_body_is_undecodable():
    with pytest.raises(json.JSONDecodeError):
        json.loads(POISON_BODY)


@pytest.mark.parametrize("seed", range(40))
def test_every_corruption_is_rejected_by_validation(seed):
    """The producer's faults and the worker's rules stay in sync."""
    bad = corrupt(GOOD, random.Random(seed))
    row, reason = coerce_row(bad)
    if row is not None:
        _, rejected = apply_rules(rows_to_table([row]), *month_window("2026-01"))
        reason = rejected["reason"].to_pylist()[0] if rejected.num_rows else None
    assert reason is not None


def test_all_corruption_kinds_are_reachable():
    kinds = {random.Random(s).choice(CORRUPTIONS) for s in range(100)}
    assert kinds == set(CORRUPTIONS)


def test_paces_to_the_target_rate():
    slept = []
    replay(iter(ROWS[:100]), ReplayOptions(rate=10, batch_size=50, dup_rate=0, resend_rate=0, malformed_rate=0),
           send=lambda b: None, sleep=slept.append)
    assert len(slept) == 2 and slept[-1] == pytest.approx(10, abs=0.5)  # 100 rows at 10 rows/s ≈ 10 s


def test_cli_defaults_match_options_defaults():
    assert parse_args([]) == ReplayOptions()
