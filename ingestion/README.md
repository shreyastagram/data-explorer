# Ingestion

Python package `ingestion`: gets NYC taxi trips from the source file into ClickHouse, once as history and then as a
live stream through SQS, and proves nothing was lost or double-counted.

## Flow

```
                      ┌──────────── loader ────────────┐
source file ──────────┤  (pickup < INITIAL_CUTOFF)     ├──────────► ClickHouse ◄── reconcile
(adapters/            │                                │            trips_raw       (expected from source
 source_files)        └─ producer ─► SQS ─► worker ────┘            rejected_rows    vs stored + queues)
                         (rest, with     (validate,                 ingest_log
                          faults)         idempotent)               load_log
                                    │
                                    └─► DLQ ─► redrive (operator tool)
```

Every stage applies the same rules (`data/validation.py`) and writes through the same adapter
(`adapters/clickhouse.py`), so a row is judged and stored the same way whichever path it took.

## Packages

| Package | Responsibility | Depends on |
|---|---|---|
| `loader/` | Stage 1. Bulk-load the zone lookup and the history slice; write the `load_log` marker | data, adapters |
| `producer/` | Stage 2. Replay the stream slice to SQS at a set rate with injected faults | data, adapters |
| `worker/` | Stage 3. SQS → validate → ClickHouse; retries, backoff, DLQ, per-message accounting | data, adapters, utils |
| `redrive/` | Operator tool. Move DLQ messages back to the main queue | adapters |
| `reconcile/` | Stage 5. Re-apply the rules to the source; compare with what was stored and queued | data, adapters |
| `data/` | **Pure domain, no I/O.** Trip schema, validation rules, history/stream split, queue message contract | — |
| `adapters/` | **All I/O.** Source files, ClickHouse tables (reads and writes), SQS `Queue` | data, config |
| `config.py` | Env configuration grouped by area: `source`, `clickhouse`, `queue`, `worker` | — |
| `utils/` | Generic helpers with no pipeline knowledge (`with_retry`) | config |

**Dependency rules** (they are what let you change one stage without reading the others):
1. Stages never import each other. What two stages share lives in `data/` (e.g. the message format producer and
   worker agree on is `data/message.py`).
2. Only `adapters/` touches files, ClickHouse or SQS. Everything in `data/` is pure and unit-tested directly.
3. Each stage's `__main__.py` only wires things together; the logic is in the stage's modules, which take their
   I/O as arguments (`replay(rows, opts, send)`, `handle(queue, client, msg)`, `render(expected, actual)`), so
   tests pass in fakes from `tests/support/fakes.py`.

Inside each stage:

```
loader/      __main__ · zones.py · trips.py
producer/    __main__ · options.py (CLI → ReplayOptions) · stream.py (ordered source rows)
             · faults.py (FaultInjector, corrupt) · replay.py (batching with carried duplicates, pacing, send)
worker/      __main__ · consumer.py (poll loop, shutdown) · handler.py (ack / retry later / poison)
             · processor.py (validate + idempotent writes)
redrive/     __main__ (redrive(src, dst))
reconcile/   __main__ · expected.py (from source) · actual.py (from ClickHouse + SQS) · report.py (pure)
```

## Where to change things

| You want to… | Change | Tests |
|---|---|---|
| Add or change a data-quality rule | `data/validation.py` (`_rules` or `coerce_row`) | `tests/unit/ingestion/test_validation.py` |
| Add a column | `data/schema.py` + `infra/clickhouse/init/01_schema.sql` | validation + integration |
| Change the message format | `data/message.py` (producer and worker both use it) | `test_data.py` |
| Add a new fault to the producer | `producer/faults.py` (faults add traffic, never replace a source row; keep RNG call order, or re-record the snapshot) | `test_producer.py` |
| Change batching or pacing | `producer/replay.py` | `test_producer.py` |
| Change retry / backoff / DLQ behaviour | `worker/handler.py`, `utils/retry.py`, `config.py` (`WorkerConfig`), `infra/elasticmq/elasticmq.conf` | `test_worker.py` |
| Add a processing step to the stream | `worker/processor.py` (`validate` → new step → `write`) | `test_worker.py` |
| Write to a new table | add a function in `adapters/clickhouse.py`, call it from the stage | integration |
| Switch queue technology | `adapters/sqs.py` (`Queue` interface: send, receive, delete, retry_after, depth) | `tests/support/fakes.py` |
| Add a reconciliation check | `reconcile/actual.py` (read it) + `reconcile/report.py` (compare and print) | `test_reconcile.py` |
| Add a new stage | new package `ingestion/<stage>/` with `__main__.py`; reuse `data/` and `adapters/`; add a compose service | new test file |

## Run

```bash
docker compose up -d                                   # loader runs once, worker keeps running
docker compose run --rm producer --rate 500            # live stream (flags: --dup-rate --resend-rate --malformed-rate --poison-every --seed)
docker compose run --rm --no-deps --entrypoint python producer -m ingestion.redrive
docker compose run --rm --no-deps --entrypoint python producer -m ingestion.reconcile
```

Rebuild the producer image after code changes: `docker compose --profile stream build producer` (it is in the
`stream` profile, so `up --build` skips it). Integration tests write to the same database and leave a marker in
`taxi.test_runs`; reconcile then reports `EVIDENCE NOT CLEAN`. For evidence: fresh `clickhouse-data` volume → loader →
full producer replay → reconcile, before running the integration suite.
