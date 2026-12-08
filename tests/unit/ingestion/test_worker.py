"""Worker message handling: ack, reject bad rows, retries, backoff, poison."""
import json

import pytest

from ingestion.config import CONFIG
from ingestion.utils import retry
from ingestion.worker.handler import handle, visibility_backoff
from support.fakes import FakeClickHouse as FakeCH
from support.fakes import FakeQueue
from support.samples import GOOD


def msg(body, receive_count=1):
    return {"MessageId": "m1", "ReceiptHandle": "r1", "Body": body,
            "Attributes": {"ApproximateReceiveCount": str(receive_count)}}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(retry.time, "sleep", lambda s: None)


def test_worker_inserts_good_rejects_bad_and_deletes():
    sqs, ch = FakeQueue(), FakeCH()
    body = json.dumps({"rows": [GOOD, {**GOOD, "fare_amount": "N/A"}, {**GOOD, "pu_location_id": 9999}]})
    assert handle(sqs, ch, msg(body)) == "ok"
    assert ch.inserts[0] == ("trips_raw", 1, {"insert_deduplication_token": "m1"})
    assert ch.inserts[1][:2] == ("rejected_rows", 2)
    assert ch.inserts[2] == ("ingest_log", 1, {"insert_deduplication_token": "m1"})
    assert ch.rows["ingest_log"] == [["m1", 1, 3, 1, 2]]  # rows_in = inserted + rejected
    assert sqs.deleted == ["r1"]


def test_worker_retries_transient_failure_then_succeeds():
    sqs, ch = FakeQueue(), FakeCH(fail_times=2)
    assert handle(sqs, ch, msg(json.dumps({"rows": [GOOD]}))) == "ok"
    assert sqs.deleted == ["r1"]


def test_worker_persistent_failure_leaves_message_with_growing_backoff():
    sqs = FakeQueue()
    for receive in (1, 2, 3):
        assert handle(sqs, FakeCH(fail_times=99), msg(json.dumps({"rows": [GOOD]}), receive)) == "failed"
    assert sqs.deleted == [] and sqs.visibility == [10, 20, 40]


def test_worker_poison_message_not_deleted_goes_to_redrive():
    sqs, ch = FakeQueue(), FakeCH()
    assert handle(sqs, ch, msg("{not json")) == "poison"
    assert sqs.deleted == [] and sqs.visibility == [0] and ch.inserts == []


def test_visibility_backoff_capped():
    assert visibility_backoff(20) == CONFIG.worker.visibility_max_s
