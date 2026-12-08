"""Ingestion pipeline: source file → (initial load | producer → SQS → worker) → ClickHouse → reconcile.

Stages (each runnable as `python -m ingestion.<stage>`, each depending only on the shared layers below):
  loader/     bulk-load history (pickup < INITIAL_CUTOFF)
  producer/   replay the rest to SQS as a live stream, with injected faults
  worker/     SQS → validate → ClickHouse (idempotent, retries, DLQ)
  redrive/    DLQ → main queue (operator tool)
  reconcile/  source vs stored counts

Shared layers:
  data/       pure domain: schema, validation rules, history/stream split, queue message contract
  adapters/   all I/O: source files, ClickHouse tables, SQS queues
  config.py   env configuration by area;  utils/  generic helpers (retry)

Rule: stages never import each other. See ingestion/README.md.
"""
