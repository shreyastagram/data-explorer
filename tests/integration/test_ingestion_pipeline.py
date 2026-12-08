"""Stream ingestion end to end: duplicates, bad rows, poison messages, per-message accounting."""
import json
import uuid

from support.integration import queue_depth, send, wait_until


def tail_count(ch, threshold):
    return ch.command(f"SELECT count() FROM trips WHERE pickup_at >= '{threshold}' AND pickup_at < '2026-02-01'")


def test_replay_with_duplicates_and_bad_rows_is_idempotent(ch, sqs, tail):
    s, url, _ = sqs
    threshold, rows, expected = tail
    run = str(uuid.uuid4())  # rejected_rows collapses repeats, so mark this run's bad row
    malformed = [{**rows[0], "fare_amount": "N/A", "run": run}, {**rows[1], "pickup_at": "garbage"}, "not-an-object"]

    send(s, url, rows + rows[:50] + malformed, batch_size=37)   # in-batch + cross-batch duplicates, bad rows
    send(s, url, rows, batch_size=50)                           # full replay, different batching
    assert wait_until(lambda: queue_depth(s, url) == 0, timeout=120)
    assert wait_until(lambda: tail_count(ch, threshold) == expected, timeout=30), \
        f"expected {expected} unique valid rows, got {tail_count(ch, threshold)}"

    assert ch.command("SELECT count() FROM rejected_rows FINAL "
                      f"WHERE reason = 'malformed:fare_amount' AND payload LIKE '%{run}%'") == 1
    # the deduplicated view never shows more than one row per trip_id
    assert ch.command(f"SELECT count() - uniqExact(trip_id) FROM trips_raw FINAL WHERE pickup_at >= '{threshold}'") == 0


def test_poison_message_goes_to_dlq(sqs):
    s, url, dlq = sqs
    marker = f"{{poison-{uuid.uuid4()}"
    s.send_message(QueueUrl=url, MessageBody=marker)

    def in_dlq():
        msgs = s.receive_message(QueueUrl=dlq, MaxNumberOfMessages=10, WaitTimeSeconds=1).get("Messages", [])
        found = [m for m in msgs if m["Body"] == marker]
        for m in msgs:  # put others back immediately
            if m["Body"] != marker:
                s.change_message_visibility(QueueUrl=dlq, ReceiptHandle=m["ReceiptHandle"], VisibilityTimeout=0)
        for m in found:
            s.delete_message(QueueUrl=dlq, ReceiptHandle=m["ReceiptHandle"])
        return bool(found)

    assert wait_until(in_dlq, timeout=90, step=1)


def test_repeated_bad_row_stored_once_and_every_message_accounted(ch, sqs, tail):
    s, url, _ = sqs
    marker = str(uuid.uuid4())
    bad = {**tail[1][0], "fare_amount": "N/A", "marker": marker}  # coerce failure: payload is the raw JSON
    ids = [s.send_message(QueueUrl=url, MessageBody=json.dumps({"rows": [bad]}))["MessageId"] for _ in range(2)]
    id_list = ",".join(f"'{i}'" for i in ids)
    assert wait_until(lambda: ch.command(f"SELECT count() FROM ingest_log WHERE message_id IN ({id_list})") == 2)
    rows = ch.query(f"SELECT rows_in, inserted, rejected FROM ingest_log WHERE message_id IN ({id_list})").result_rows
    assert rows == [(1, 0, 1), (1, 0, 1)]
    assert ch.command(f"SELECT count() FROM rejected_rows FINAL WHERE payload LIKE '%{marker}%'") == 1
