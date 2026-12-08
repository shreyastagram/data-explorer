"""Stage 3 — worker: SQS → validate → ClickHouse, exactly-once in effect.

Run: `python -m ingestion.worker` (long-running).

  processor.py  rows of one message → coerce + rules → trips_raw / rejected_rows / ingest_log (with retries)
  handler.py    one SQS message → ack | retry later with growing backoff | leave poison for the DLQ
  consumer.py   long-polling loop with graceful shutdown

Guarantees:
- a bad row is rejected on its own; the message and the stream continue;
- idempotency: insert_deduplication_token = MessageId (redelivery is a no-op) plus content-keyed
  ReplacingMergeTree (duplicate rows across messages collapse);
- transient failures: in-process retries, then message-level backoff via visibility timeout, then the
  DLQ after maxReceiveCount (infra/elasticmq/elasticmq.conf);
- accounting: one ingest_log row per processed message (rows_in = inserted + rejected).
"""
