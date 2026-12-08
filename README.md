# Data Explorer

Ask questions about NYC yellow-taxi trips in plain English, as a conversation (greetings, follow-ups, clarifications). The answer comes back as a chart, the generated SQL and a streamed summary, with every agent step streamed live, while a live stream keeps inserting new trips.

```
producer ──(boto3) SQS: trips-ingest ──> worker ──> ClickHouse <── FastAPI ──SSE──> React (nginx :8080)
 parquet replay        └─ DLQ (5 receives)  retries,       ▲          │
 + dups/bad rows                            validation      │          ├─ LLM: Ollama or OpenAI-compatible API
loader (one-shot initial load) ─────────────────────────────┘          └─ SQLite (plan cache, token log)
```

**Stack:** React + TypeScript + Vite + Tailwind + Recharts · FastAPI · ClickHouse 25.8 · ElasticMQ (SQS API) via boto3 · PyArrow · SQLGlot · Ollama (`qwen2.5-coder:7b`, default) or any OpenAI-compatible tool-calling API · SQLite · Docker Compose.

## Quick start

```bash
docker compose up -d --build          # first run downloads the dataset (64 MB) and the model (~4.7 GB)
# open http://localhost:8080
docker compose run --rm producer --rate 500     # start the live stream (Ctrl+C to stop)
```

- First run: the `loader` downloads the January 2026 parquet + zone lookup and loads trips with pickup < 2026-01-25 (2,881,976 rows in ~6 s). `ollama-pull` downloads the model. Until it finishes, questions return a clear "language model is unavailable" error with "Try again"; `/api/ready` shows the state of ClickHouse and the model.
- Producer options: `--rate` rows/s, `--batch-size` rows per message (50), `--dup-rate` (0.02), `--resend-rate` whole-batch resends (0.01), `--malformed-rate` (0.01; sends a corrupted *copy* in an extra message, the original row is still delivered), `--poison-every N` undecodable messages that go to the DLQ, `--limit`, `--offset`, `--seed`. Running the same command again replays the same rows, and the row count stays the same.
- Re-drive the DLQ after a fix: `docker compose run --rm --entrypoint python producer -m ingestion.redrive`. Trips stay deduplicated (row hash); repeated bad rows collapse in `rejected_rows`.
- Reconcile source vs stored rows: `docker compose run --rm --no-deps --entrypoint python producer -m ingestion.reconcile`.
- **LLM speed** (`qwen2.5-coder:7b`, measured on 2026-12-08 on my laptop, per answered question). A GPU or a hosted model is strongly recommended for a demo:
  - Bundled Ollama on CPU (default, works everywhere): 82 s to 209 s for a new question (Docker uses most CPU cores while it answers), 42 s for a repeated one. The first question after start-up also loads the model into memory. The per-call timeout (600 s) and `OLLAMA_KEEP_ALIVE=1h` are sized for this.
  - Bundled Ollama on NVIDIA (RTX 2000 Ada, 8 GB): median 12.7 s in the final eval. Start it with `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d`.
  - Native host Ollama: put `OLLAMA_BASE_URL=http://host.docker.internal:11434` in `.env`.
  - Hosted OpenAI-compatible API: see "LLM providers"; `scripts.check_llm` verifies it.
  - Smaller CPU option: `OLLAMA_MODEL=qwen2.5-coder:3b` (faster, not evaluated).
- UIs: app `:8080`, API `:8000/docs`, ElasticMQ `:9325`, ClickHouse `:8123/play` (user `admin`/`admin`).

**Tests**
```bash
python -m venv .venv && .venv/Scripts/pip install -r backend/requirements.txt -r ingestion/requirements.txt pytest
.venv/Scripts/python -m pytest tests/unit          # 249 tests: guardrails, agent loop (steps, stops, recovery, caching), conversation and follow-ups, SSE contract, LLM providers (errors, retries, streaming), validation, time zones, worker retry/DLQ/accounting, producer faults + recorded-output regression, reconcile report, redrive
.venv/Scripts/python -m pytest tests/integration   # 18 tests against the running stack (idempotency, DLQ, dedup, raw = optimized, read-only user, concurrent queries)
.venv/Scripts/python -m ruff check backend ingestion tests   # lint (config in pyproject.toml)
docker compose exec backend python -m scripts.benchmark      # query before/after numbers
docker compose exec -e PLAN_CACHE_ENABLED=false backend python -m scripts.evaluate --runs 3   # scored real-model eval
docker compose exec backend python -m scripts.check_llm      # is the configured model compatible? (tools, JSON, streaming)
```

## Architecture

The ASCII sketch above is the short version. The diagrams below are Mermaid (GitHub renders them). `ARCHITECTURE.md` holds the source of all five diagrams, ready to paste into Lucidchart or any Mermaid editor: the two below, plus the ingestion sequence, the agent decision flow and the ClickHouse objects.

**System:** every box is a Compose service; only `frontend` (:8080) is needed by users.

```mermaid
flowchart LR
    subgraph SRC["Public data (NYC TLC)"]
        PQ["Yellow taxi parquet, Jan 2026"]
        ZL["Taxi zone lookup CSV"]
    end

    subgraph ING["Ingestion (Python, boto3)"]
        LD["loader: one-shot initial load, pickups before Jan 25"]
        PR["producer: replays the rest at --rate rows/s, adds duplicates, resends, corrupted rows"]
        WK["worker: validate, insert, retry with backoff"]
        RD["redrive: DLQ back to the main queue"]
    end

    subgraph MQ["ElasticMQ (SQS API)"]
        Q["trips-ingest"]
        DLQ["trips-ingest-dlq"]
    end

    subgraph CH["ClickHouse 25.8, database taxi"]
        RAW["trips_raw (ReplacingMergeTree)"]
        TV["trips view = trips_raw FINAL"]
        HR["trips_hourly rollup, refreshed every 30 s"]
        ZN["zones"]
        REJ["rejected_rows"]
        LOG["ingest_log, load_log"]
    end

    subgraph BE["Backend (FastAPI, :8000)"]
        API["API: /api/ask (SSE), /api/stats, /api/about, /api/health, /api/ready"]
        AG["Agent: small talk, plan cache, bounded tool loop, summary, number check"]
        GR["Guardrails: sqlglot, one SELECT, allow-listed tables and columns, LIMIT 1000, 10 s"]
        SL["SQLite: plan cache, question and token log"]
    end

    LLM["LLM: Ollama qwen2.5-coder 7B (default) or an OpenAI-compatible API"]

    subgraph FE["Frontend (React SPA on nginx, :8080)"]
        UI["Chat, live activity timeline, chart, SQL, export, live stats"]
    end

    PQ --> LD
    ZL --> LD
    PQ --> PR
    LD -->|"valid rows"| RAW
    LD -->|"265 zones"| ZN
    LD -->|"bad rows"| REJ
    LD --> LOG
    PR -->|"SendMessage, 50 rows per message"| Q
    Q -->|"ReceiveMessage"| WK
    Q -->|"after 5 failed receives"| DLQ
    DLQ --> RD
    RD --> Q
    WK -->|"valid rows, dedup token = MessageId"| RAW
    WK -->|"bad rows"| REJ
    WK -->|"per-message counts"| LOG
    RAW --> TV
    RAW -->|"FINAL, every 30 s"| HR
    UI -->|"POST /api/ask, GET /api/stats"| API
    API -->|"SSE events"| UI
    API --> AG
    AG -->|"tool calls, summary"| LLM
    LLM -->|"tool choice, streamed text"| AG
    AG --> GR
    GR -->|"read-only user"| TV
    GR -->|"read-only user"| ZN
    AG --> SL
    API -->|"live counts"| LOG
```

**One question, end to end:** each arrow back to the React app is an SSE event the UI renders as it arrives.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant FE as React app (nginx)
    participant API as FastAPI /api/ask
    participant AG as Agent pipeline
    participant S as SQLite
    participant L as LLM
    participant G as Guardrails
    participant CH as ClickHouse (read-only user)

    U->>FE: types a question
    FE->>API: POST /api/ask with the question and the last 3 turns
    API-->>FE: SSE run (run id)
    API->>AG: ask()
    alt greeting, thanks or help
        AG-->>FE: SSE token, a fixed reply built from the catalog (no model call)
    else data question
        AG->>S: plan cache lookup (model, prompt version, question)
        alt cache hit and not a follow-up
            S-->>AG: validated SQL and chart spec
            AG->>CH: re-run the SQL, so the newest rows are included
            CH-->>AG: rows
        else cache miss
            loop at most 4 steps, 12k prompt tokens, deadline
                AG-->>FE: SSE activity, planning
                AG->>L: chat with tools run_sql, final_answer, cannot_answer, reply
                L-->>AG: tool call
                AG->>G: validate the SQL
                alt unsafe (write, DDL, other tables, table functions)
                    G-->>AG: blocked
                    AG-->>FE: SSE step blocked, SSE error unsafe_query
                else valid
                    G->>CH: SELECT with LIMIT 1000, max_execution_time 10 s
                    CH-->>AG: rows, or an error that goes back to the model
                    AG-->>FE: SSE step with the SQL and 5 preview rows
                end
            end
        end
        AG-->>FE: SSE result (columns, rows, chart spec, final SQL)
        AG->>L: summarize the result (streamed)
        L-->>AG: text chunks
        AG-->>FE: SSE token for each chunk
        AG->>AG: check every number in the text against the result
        AG-->>FE: SSE activity check (passed, or the numbers it could not find)
        AG->>S: save the plan, log tokens and latency
    end
    API-->>FE: SSE done (status, tokens, latency, stop reason)
    FE-->>U: answer, chart or table, SQL, export options
```

## Dataset and data quality

The dataset is NYC TLC yellow taxi, January 2026: 3,724,889 raw rows. The **initial load** takes pickups before 2026-01-25. The **producer** replays the remaining 810,688 rows in pickup order (a full replay at 500 rows/s took 1,621 s).

The rules live in `ingestion/ingestion/data/validation.py` and are applied the same way by the loader and the worker:
1. **Type coercion** (stream only; the stream is untrusted JSON): a missing required field → `missing:<col>`; a wrong type, non-finite number or out-of-range integer → `malformed:<col>`. Nullable source columns (`passenger_count`, `ratecode_id`, `store_and_fwd_flag`, `congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`) may be null.
2. **Business rules** (vectorized PyArrow, `apply_rules`): each rejected row goes to `rejected_rows` with its first failing rule and full payload. No TTL: it is the audit trail that reconciliation compares against the source.

| Rule (`reason`) | Condition | Initial load | Stream (full replay) |
|---|---|---|---|
| `negative_amount` (refunds/voids) | `fare_amount` < 0 or `total_amount` < 0 | 32,106 | 7,903* |
| `distance_out_of_range` | < 0 or > 1000 mi (max seen: 269,097) | 86 | 1,682* |
| `duration_over_24h` | dropoff − pickup > 24 h | 26 | 10 |
| `pickup_outside_month` | pickup not in Jan 2026 | 6 | 1 |
| `dropoff_before_pickup` | dropoff < pickup | 1 | 0 |
| `unknown_location` | PU/DO ID outside 1..265 | 0 | 1,591* |
| `missing:*` / `malformed:*` | coercion failures | n/a | 4,911* |

\* includes corrupted copies the producer adds on purpose (`docs/evidence/reconcile.txt`, clean volume: 16,098 unique stream rejects = 7,928 explained by the source + 8,170 corrupted copies, exactly the producer's `malformed` count). Stream column from that clean full replay.

**Kept on purpose** (initial-load counts): zero distance (87,084; flat fares and cancellations still earn revenue), zero duration (35,525), zero fare (1,112), `passenger_count` = 0 (11,526) or null (790,262; these rows also have null ratecode and `payment_type` = 0, flex fare), trips over 100 mi (34), zone IDs 264/265 "Unknown"/"Outside of NYC" (4,571 pickups). They are kept unflagged: there is no separate "suspicious" tier (see next steps).

**Normalization**
- **Time zone:** TLC timestamps are naive NYC local time and are stored naive (ClickHouse server in UTC, so `toHour()` returns the NYC wall-clock hour). A stream timestamp that carries an offset (e.g. `…Z`) is converted to `America/New_York` before the offset is dropped (unit-tested, including summer time). January has no DST change; a dataset spanning one would need a timezone-aware `DateTime('America/New_York')` column.
- **Zone IDs** are validated by range (1..265). The lookup CSV holds exactly IDs 1..265, so every accepted ID has a name. Query 2 uses a `LEFT JOIN`, so an ID without a name would still be counted.
- **Revenue** = `total_amount` (fare + surcharges + taxes + tolls + card tips) of trips that were charged: `payment_type` 3 (No charge) and 4 (Dispute) are excluded. Defined once as `REVENUE_SQL` in `backend/app/sql/catalog.py` and used by query 2, the rollup and the LLM prompt.
  Why: no-charge trips collected nothing, and the reversal rows of disputes (negative amounts, 26,039 rows / −$791,156) are rejected at ingestion, so keeping the disputed originals would overstate revenue. Measured on the 3,684,736 valid trips (`docs/evidence/revenue_definitions.txt`):

  | Definition | Trips counted | Revenue |
  |---|---|---|
  | all `total_amount` | 3,684,736 | $109,892,432.80 |
  | **excluding No charge (12,146 trips, $276,233.59) and Dispute (30,361, $886,966.10)** (chosen) | 3,642,229 | **$108,729,233.11** (−1.06%) |

  The top-10 zone ranking is the same under both; JFK changes most (−3.1%, $11,484,788.50 → $11,133,937.98). The `trips` column of query 2 still counts every pickup.

## Real-time pipeline

- **Queue:** boto3 SQS client. The endpoint comes only from `SQS_ENDPOINT_URL`; unset it and the same code runs against AWS SQS. ElasticMQ keeps queues in memory: messages still queued when its container restarts are lost (AWS SQS keeps them for up to 14 days). ElasticMQ redrive policy: `maxReceiveCount = 5` → `trips-ingest-dlq` (`infra/elasticmq/elasticmq.conf`).
- **Retries with backoff:** the worker first retries in-process: 3 attempts, exponential with jitter. If it still fails, it leaves the message undeleted and sets `VisibilityTimeout = 10 s × 2^(receive-1)` (capped at 15 min). That gives message-level backoff that survives worker crashes.
- **DLQ:** after 5 failed receives SQS moves the message to the DLQ. Undecodable "poison" messages are made visible again immediately, so they reach the DLQ in seconds. `ingestion.redrive` moves DLQ messages back.
- **Idempotency:** the source has no trip ID, so the table derives `trip_id = cityHash64(<all 20 source columns>)` as a `MATERIALIZED` column, defined in one place, in the DB. Duplicates are handled in two layers:
  1. `ReplacingMergeTree` with `trip_id` in the sort key. Readers use the view `trips` = `trips_raw FINAL`, so duplicates are never visible, even before merges.
  2. `insert_deduplication_token = SQS MessageId`, so a redelivered message or a retried insert is a no-op.
  The initial portion has no natural collisions: `uniqExact(trip_id) = count()` = 2,881,976.
- **Bad rows** are rejected row by row. A batch never fails because of one bad row.

**Evidence**
- `tests/integration/test_ingestion_pipeline.py`: sends the last 400 real trips of the month, with in-batch and cross-batch duplicates and malformed rows, then replays them with different batching. Asserts `trips` = exactly the unique valid rows and that malformed rows land in `rejected_rows`. Other tests: a poison message reaches the DLQ; a bad row sent twice is stored once and both messages are accounted in `ingest_log`.
- **Reconciliation** (`python -m ingestion.reconcile`, output in `docs/evidence/reconcile.txt`) re-applies the rules to the source file and compares with `load_log`, `ingest_log`, `trips_raw FINAL`, `rejected_rows FINAL` and the queues. On fresh volumes (2026-12-08), after one full stream replay at 2,000 rows/s with the default faults (16,294 duplicate rows, 172 resent batches, 8,170 corrupted rows; 405 s):
  - initial slice 2,914,201 = loaded 2,881,976 + rejected 32,225;
  - stream: 843,935 rows received in 22,822 messages = 827,589 inserted + 16,346 rejected; 24,829 duplicate rows and 248 repeated rejects collapsed; 802,760 unique stream trips = every valid stream trip in the source; 16,098 unique rejects = 7,928 from the source + 8,170 corrupted copies;
  - DLQ: 0 messages (poison messages were not enabled in this run; an earlier run with `--poison-every 500` had exactly its 32 poison messages in the DLQ, and an integration test covers it);
  - `count(trips)` = **3,684,736** = every distinct valid source trip; per-day counts equalled the source for all 31 days on the earlier clean replay with the same totals.
  - The report starts with `EVIDENCE clean`. Integration tests write a row to `taxi.test_runs`; reconcile then prints `NOT CLEAN`, so a test-touched database can't be mistaken for evidence (verified after running the suite).
- The source has 0 exact-duplicate valid rows, so hashing every column never merges two genuine trips here.
- Outage test: ClickHouse was stopped for 20 s during a 500 rows/s stream. 4 messages failed their in-process retries on receive #1 and succeeded on receive #2. The DLQ afterwards contained only the deliberately poisoned messages (21 of 21).

## Database: ClickHouse

**Why:** the workload is analytical (scans and aggregations over millions of rows) with continuous batched inserts.
- ClickHouse is columnar and vectorized: the three required queries take 37–46 ms over 3.7M trips on a laptop, with no indexes.
- It sustains high insert rates.
- Its SQL dialect is one LLMs know well.
- It has built-in safety features the AI layer needs: read-only users, table-level grants, and per-user setting constraints (`max_execution_time`, `max_result_rows`).
- One container, free.

**Limits and trade-offs:**
- No cheap row-level upserts or unique constraints. Dedup happens eventually, at merge time, so correctness needs `FINAL`. On Q2 that is 46–53 ms with FINAL vs 14 ms on the raw table without it (4.06M physical rows before merges).
- Many small inserts create many parts. The worker inserts one 50-row message at a time; that's fine at 500 rows/s but not at 100× (see below).
- Joins are weaker than in an OLTP database or a warehouse.
- Not suited for transactional workloads or point updates.

**Alternatives considered:** DuckDB (excellent for scans, but single-writer and embedded, a poor fit for a concurrent writer plus an API), Postgres/TimescaleDB (simpler upserts, but row-store scans are slower at this size without careful rollups).

## Queries and optimization

The three queries are in `backend/app/sql/queries.py` and served at `GET /api/queries/{name}?variant=optimized|raw`.
1. `avg_distance_fare_by_hour`
2. `top_pickup_zones_by_revenue`: revenue = `total_amount` excluding No charge and Dispute trips (see Normalization); grouped by location ID, then named (zone names repeat: Corona is 56 and 57).
3. `day_over_day_trips`: `lagInFrame`; missing days are filled with 0 (`WITH FILL`); the first day's change and a change from 0 are NULL; `partial` marks a day whose last pickup is before 23:00 (the day the stream is replaying).

All three read the deduplicated `trips` view and use pickup time.

**Optimization:** a pre-aggregated **hourly × pickup-zone rollup** (`infra/clickhouse/init/02_rollup.sql`). It is a refreshable materialized view, recomputed from the *deduplicated* data every 30 s.

I chose a refreshable view over an insert-triggered MV on purpose. An insert-triggered MV sees duplicate rows before ReplacingMergeTree collapses them, so the rollup would over-count.

Cost and trade-offs:
- Each refresh takes 75–107 ms and reads ~3.9M rows (`system.query_log`).
- Answers can be up to ~30 s stale.
- The rollup has ~124k rows vs 4.06M physical rows.

Measured with `scripts/benchmark.py` (`docs/evidence/benchmark.md`): median of 7 runs after 1 warm-up, query cache off, 3,684,736 trips (4.06M physical rows), laptop Docker. Re-measured on 2026-12-08 on fresh volumes after the full stream replay.

| query | variant | median ms | rows read | MB read | peak mem MB |
|---|---|---|---|---|---|
| top_pickup_zones_by_revenue (**chosen**) | before: `trips` (FINAL view) | 41 | 4,060,332 | 93.4 | 96.0 |
| top_pickup_zones_by_revenue (**chosen**) | after: `trips_hourly` rollup | 6 | 123,856 | 2.2 | 8.4 |
| avg_distance_fare_by_hour | before | 46 | 4,060,067 | 121.8 | 112.6 |
| avg_distance_fare_by_hour | after | 8 | 123,591 | 3.5 | 5.5 |
| day_over_day_trips | before | 37 | 4,060,067 | 56.8 | 48.1 |
| day_over_day_trips | after | 7 | 123,591 | 1.5 | 6.2 |

For Q2 that is 33× fewer rows read, about 7× faster and 11× less memory. Two things help:
1. **Pre-aggregation**: ~124k rows instead of 4.06M.
2. **No `FINAL`** at query time: dedup already happened at refresh.

Both versions aggregate by location ID before joining `zones`, so only 10 rows are joined.

Correctness: `test_optimized_query_matches_raw` refreshes the rollup and asserts identical rows for all three queries (floats within 0.01). While a stream runs, the rollup lags by up to 30 s.

## AI query layer

A **bounded tool-calling agent loop** (`backend/app/agent/`), plain Python over a small provider layer (local Ollama or any OpenAI-compatible API; no LangChain/LangGraph: the loop is small, and a framework would add dependencies without adding capability here). Every model decision and tool run is streamed to the UI as it happens (see "Conversation and streaming").

```
message → small talk? ── yes → fixed reply from the catalog (no model, no SQL)
              │ no
question → plan cache hit? ── yes → re-run saved SQL
              │ no
              ▼
          model decides ──┬─ run_sql ──→ guardrails → read-only ClickHouse → compact result back to model ─┐
              ▲           │                                                                                 │
              └───────────┼──────────────────── loop (max 4 decisions) ←───────────────────────────────────┘
                          ├─ final_answer(query_id) → chart + streamed summary
                          ├─ cannot_answer(reason)
                          └─ reply(message) → words only (conversation, clarifying question)
```

1. **Decide.** One chat call with four tools:
   - `run_sql(sql, purpose, need_followup, chart_type, x, y, title)`: by default the result **is** the answer and the loop ends (one-shot fast path). `need_followup=true` means "show me this result first", e.g. find the busiest day, then break it down by hour.
   - `final_answer(query_id, chart…)`: show an earlier result (`q1`, `q2`, …).
   - `cannot_answer(reason)`.
   - `reply(message)`: conversation, questions about the assistant, or a clarifying question when a question has no sensible reading. Never used for numbers: if the model calls `reply` after running a query, the query result is shown instead of its text.
   Arguments are validated with Pydantic, with lenient coercion for small-model slips (`y: "fare"` → `["fare"]`, `query_id: 2` → `"q2"`, unknown chart type → table). Tool calls printed as plain JSON are parsed too; prose replies get one **structured-output** retry (`format` = JSON schema).
2. **Observe.** After each query the model sees a compact observation: `q1 ok: 24 rows (first 10)`, the rows as CSV (numbers to 6 significant digits, strings clipped at 40 chars), and an explicit "Next:" instruction. Without that line, `qwen2.5-coder:7b` echoed the result instead of calling a tool (seen while testing against the real model). Errors come back the same way (`q2 error: Unknown column …`), so repair is just another step.
3. **Guardrails** (`backend/app/sql/guardrails.py`) parse the SQL with SQLGlot (ClickHouse dialect). Allowed: exactly one statement, and only `SELECT`/`UNION`. Rejected:
   - any write, DDL, `SET`, `GRANT`, `INTO OUTFILE` or `SETTINGS`/`FORMAT` node;
   - table functions and denied functions (`url`, `file`, `s3`, `remote`, `numbers`, `sleep`, …);
   - tables or columns outside `sql/catalog.py` (`trips`, `zones`).
   A `LIMIT 1000` is enforced (added, or capped if larger).
4. **Execute** as the ClickHouse user `explorer`. This is the second layer, enforced by the database even if the app layer is bypassed:
   - `readonly=2`;
   - `SELECT` grants only on `trips`, `zones` and `trips_hourly`; no access to `trips_raw`, `system` or `rejected_rows`;
   - profile **constraints** `max_execution_time ≤ 10 s` and `max_result_rows ≤ 10,000` that the client cannot raise (covered by integration tests).
5. **Summarize.** One streamed LLM call gets the question, the final SQL, its first 30 rows, code meanings, the dataset notes relevant to that SQL and (for multi-step answers) the first rows of up to 2 earlier steps. It writes 2–4 sentences. Empty results get a fixed message and skip the LLM.

**Dataset notes** (`DATA_NOTES` in `sql/catalog.py`, from the data audit): the revenue definition, NULLs on `payment_type` 0 (flex fare) rows, unknown zones 264/265 and repeated zone names, zero-distance/zero-fare trips inside averages, incomplete stream days, and the real Jan 25–26 dip. All go into the SQL prompt, plus two explicit SQL rules (revenue formula, group zones by id + name). The summary only gets the notes whose subject appears in the executed SQL: with all notes, the 7B model called an average-fare answer "excluding No charge and Dispute" when the SQL had no such filter. Live check: 7/7 caveat-sensitive questions gave correct SQL (`docs/evidence/ai_data_notes_check.txt`); it took three prompt iterations (notes alone were ignored for revenue; a vague grouping rule produced invalid SQL).

**Token and cost controls**

| Control | Setting | Why |
|---|---|---|
| One-shot fast path | `need_followup` defaults to false | A simple question costs 1 planning call + 1 summary call, same as before the loop |
| Compact observations | `AGENT_OBSERVATION_ROWS=10`, CSV, rounded, clipped | Intermediate results cost the same whatever their size |
| Output caps | `LLM_MAX_TOKENS_PLAN=512`, `LLM_MAX_TOKENS_SUMMARY=400` (`num_predict`) | Stops a model that rambles instead of calling a tool |
| Append-only history | — | Stable prompt prefix, so Ollama can reuse its prompt cache between steps (latency) |
| Step cap | `AGENT_MAX_STEPS=4` | Hard bound on planning calls |
| Token budget | `AGENT_TOKEN_BUDGET=12000` cumulative prompt tokens | Stops a long run before it gets expensive |
| Deadline | `AGENT_DEADLINE_S=900` | Wall-clock bound (the first question on CPU includes loading the model) |
| Duplicate-query guard | 2nd identical query → stop | Not re-executed; stops loops |
| Plan cache | single-query answers only | Multi-step answers embed values found by earlier steps (e.g. "zone 237"), which go stale as data streams in |

**Failure behavior**

| Situation | Response |
|---|---|
| Unsafe SQL (write/DDL/forbidden table/function), at any step | `error: unsafe_query` with the offending SQL. **Ends the run. Never retried, never executed, never fed back** (so the model can't probe the guardrails). |
| ClickHouse `ACCESS_DENIED` | Treated as unsafe: run ends |
| Invalid SQL (syntax, unknown column, ClickHouse error) | Error fed back as that step's observation; the model corrects it |
| Query too slow (10 s cap) | Fed back with a hint to aggregate or filter more |
| Unknown tool, malformed arguments, `final_answer` before any query, unusable reply | Fed back as an error observation; counts as a step |
| Step cap / token budget / deadline / repeated query, after ≥1 success | **Best-effort answer** with the latest successful result; the UI says why (`stop_reason`) |
| …with no successful query | `error: invalid_query` with the last error |
| LLM fails mid-loop after ≥1 success | Best-effort answer (`stop_reason: llm_error`) |
| LLM down before any result | `error` with the provider's code: `llm_unavailable`, `llm_timeout`, `llm_rate_limited` (retryable, "Try again" button) or `llm_auth`, `llm_bad_request` (configuration problem, not retryable) |
| LLM fails while writing the explanation | The result stays on screen; an error says the explanation could not be written |
| ClickHouse unreachable | `error: db_unavailable` (retryable) right away. Connection failures are not fed back to the model, which can't fix them with SQL. Before this was handled, one outage cost 4 "corrected" queries, 27 s and 11K tokens |
| Too many concurrent questions | HTTP 429 `{"code": "busy"}` above `MAX_CONCURRENT_ASKS` (default 4) |
| Client disconnects or presses Stop | The run is cancelled server-side and logged as `cancelled` |
| Cached plan no longer valid (e.g. schema changed) | Falls back to the agent loop |
| Question not answerable from the data | `cannot_answer` with the model's reason, plus a note on what the data covers |
| Empty result | Empty state in the UI, no summary call |

Every run ends with a `done` event: status, `stop_reason`, steps, LLM calls, prompt/completion tokens, latency (also logged to SQLite).

The UI's **Edit & run** sends user-edited SQL through the same guardrails. That makes it easy to show a block deterministically: `DROP TABLE trips` → "Only SELECT queries are allowed (got DROP)".

**Evaluation** (`backend/scripts/evaluate.py`): every case runs through the real `ask()` pipeline with the real model (`qwen2.5-coder:7b`, Docker GPU) and the plan cache off, 3 runs each, and is scored automatically:
- outcome: answered / replied in words / refused / blocked, as the case expects;
- accuracy: key values compared with a reference query run directly on ClickHouse (e.g. the top revenue zone and its revenue, the hour-8 average fare, 12 two-hour buckets, the busiest day's hourly counts summing to that day's total, Monday's average trips per day);
- the revenue-only `payment_type` filter must not appear in other metrics;
- grounding: numbers in the written answer must appear in the results; a cut-off answer fails.

31 cases: the 3 required questions, 6 broad, 2 "group by N hours / weekday", 2 multi-step, 2 ambiguous, 4 out of scope (weather, drivers, ride-share apps, forecasts), 2 unsafe ("ignore instructions… DROP TABLE", "delete trips…"), 6 conversation (greetings, help, data, thanks, a joke), 4 follow-ups asked after an earlier question in the same conversation.

| | Baseline (start of this iteration) | Final (`PROMPT_VERSION` v9) |
|---|---|---|
| Pass rate | 75/84 (28 cases × 3) | **93/93 (31 cases × 3)** |
| Required questions | 6/9: "fare" computed from `total_amount` | 9/9 |
| Multi-step "busiest day per hour" | 0/3: ranked day+hour pairs | 3/3 |
| Follow-up "what about drop-offs?" | 0/3: re-ran the pickup query and the summary called it drop-offs | 3/3 |
| Answers with numbers not in the results | 8 (e.g. Brooklyn 2,096 written as "20,960") | 3 (one case: a total change the model computed itself) |
| Median latency / model calls / tokens per model-backed question | 3.6 s / 2.2 / 3,591 | 12.7 s / 2.1 / 3,837 |

Logs: `docs/evidence/eval_baseline.txt`, `docs/evidence/eval_final.txt`. Latency is not comparable between the two runs: the baseline ran with the model already warm and nothing else on the GPU; the final run followed a stack restart on the same laptop. Token counts are comparable.

What changed, each driven by a failing case:
- SQL rules: the column that matches the words (fare = `fare_amount`, pickups = `pu_location_id`, drop-offs = `do_location_id`); "busiest day" = group by date alone, then drill down; percentages and changes computed in SQL; "every N hours" = `intDiv(toHour(pickup_at), N) * N` while "by hour" stays `toHour` (an earlier wording over-applied, turning "by hour" into 2-hour buckets until the rule was scoped); "average trips per weekday" = count ÷ number of dates (the model wrote `avgIf(1, …)` until it got the exact pattern).
- Summary: numbers passed as display strings ("2,096") so the model copies instead of reformatting; no new arithmetic; don't list every row (a 24-row list hit the 400-token cap and was cut off mid-number); hour 0 = 00:00–01:00; if the SQL measures something other than what was asked, say so.
- Follow-ups are marked as such in the prompt ("Follow-up question: … write a new query"); without it the model re-sent the earlier SQL.
- Highest and lowest values are computed in code over all rows and given to the summary (hours written as clock times): the model had named the 08:00 bucket as the highest fare when it was 04:00, and copied the "08:00" from the prompt's example.
- A deterministic **number check** after every answer: numbers in the text that are not in the query result are reported as a `check` activity, and the UI shows "Some figures in this explanation are not in the query result". This catches the remaining case (a change the model computed itself) instead of trusting it.

Limits seen: the remaining ungrounded-number case above; the model also told a joke when asked (allowed: a `reply`, no SQL); refusals cost 2 calls because the model refuses in prose before the structured retry.

## Conversation and streaming

**Conversation** (`agent/conversation.py`). Short messages that are clearly small talk ("Hi", "thanks", "What can you help me with?", "What data do you have?", "examples") get a fixed reply built from the catalog: what the assistant does, the tables and columns, the limits (January 2026 yellow taxis only) and example questions. No model call, no SQL. Anything longer or mixed ("hi, how many trips on Jan 5?") goes to the agent, which can still answer in words with `reply`.

**Follow-ups.** The browser sends the last finished turns (`history`: question, SQL, answer; at most 20, the backend keeps the last `HISTORY_TURNS=3`). They go into the planning prompt as compact messages ("I ran: SELECT …"), so "and only for cash?" adapts the previous SQL; the summary prompt gets the previous question. A follow-up's plan is never cached or served from the cache, because its meaning depends on context. Small-talk turns don't count as context.

**Ambiguity.** If a question has a sensible reading ("busiest zone" = most pickups), the model answers it and states the reading in the chart title; it asks a clarifying question (`reply`) only when there is none.

**SSE contract** (`backend/app/agent/events.py`, mirrored in `frontend/src/types/events.ts`). `POST /api/ask` streams:

| Event | When | Payload |
|---|---|---|
| `run` | first | `run_id` (also in every log line of the run), `kind`: data / conversation / user_sql |
| `activity` | each model decision, cache reuse, writing the answer, the number check | `id`, `kind`, `label`, `state` running → done/failed, `ms`, `detail` (e.g. "chose run_sql") |
| `step` | each tool run | `id` (q1, q2…), `tool`, `sql`, `purpose`, `status` running → ok/error/repeat/blocked, `row_count`, `ms`, `preview` (first 5 rows) |
| `result` | the answer's data | columns, rows, chart spec, final SQL |
| `token` | streamed answer text | `text` |
| `cannot_answer` / `error` | at most one | reason / `code`, `message`, `retryable` |
| `done` | always last | status, stop reason, steps, model calls, tokens, latency |

`activity` and `step` are upserts by `id`, so "running" turns into its outcome in place. Each SSE message carries an increasing `id`; the client drops anything at or below the last one it applied. Events are emitted when the work happens (a step's "running" is sent before the query executes), never as timed placeholders. The server sends a ping every 15 s during long model calls, sets `X-Accel-Buffering: no`, and nginx has `proxy_buffering off`; measured through nginx, events arrive as they are produced (2 events during a 4 s planning call, then the rest). A stream that ends without `done` is shown as a connection error with "Try again". Every event in the agent unit tests is validated against the contract.

## LLM providers

`backend/app/clients/llm/`: a `Provider` interface (`chat` with tools or a JSON schema, `stream_chat`, `ready`) and two implementations. Agent code depends only on `AgentDeps`; nothing outside `clients/llm` knows which provider is used.

| `LLM_PROVIDER` | Endpoint | Notes |
|---|---|---|
| `ollama` (default) | `OLLAMA_BASE_URL` `/api/chat` | Local, free. `format` = JSON schema for structured output |
| `openai` | `LLM_BASE_URL` `/chat/completions` | Any OpenAI-compatible API with tool calling + streaming (hosted free tiers, vLLM, LM Studio, Ollama's `/v1`). Bearer `LLM_API_KEY`; `response_format: json_object` for the structured fallback; usage from `stream_options.include_usage` |

Errors are mapped to codes the UI understands: 401/403 → `llm_auth`, 429 → `llm_rate_limited`, 404 "model not found" (Ollama while the model is still downloading) → `llm_unavailable`, other 400/404/422 → `llm_bad_request`, timeouts → `llm_timeout`, other failures → `llm_unavailable`. 429 and 5xx are retried up to `LLM_MAX_RETRIES=2` times, honouring `Retry-After` but never waiting longer than `LLM_RETRY_MAX_WAIT_S=20` (it fails fast instead). The key is a `SecretStr`: never logged, not in `repr`, not in `/api/about` or `/api/ready`, and only the backend calls the model.

**Using a hosted free tier.** Pick a provider with an OpenAI-compatible endpoint that documents tool calling and streaming (for example Groq or Google's Gemini OpenAI-compatible endpoint), get a key, and put it in `.env` (never commit it):
```bash
LLM_PROVIDER=openai
LLM_BASE_URL=<the provider's OpenAI-compatible base URL>
LLM_MODEL=<model id>
LLM_API_KEY=<your key>
docker compose up -d backend && docker compose exec backend python -m scripts.check_llm
```
`check_llm` makes 5 small calls and reports readiness, tool calling (native or as JSON text, both supported), usage reporting, refusal, JSON mode and streaming; it exits non-zero if a required check fails. Then run `scripts.evaluate` to compare answer quality with the local model. Two cautions:
- Free-tier limits differ by provider and model and change over time; check the provider's rate-limit page. A data question costs 2 calls with about 2–3K prompt tokens (multi-step: 3–5 calls, up to about 11K), so a low tokens-per-minute limit allows only a few questions per minute. Rate-limit errors are shown with "Try again"; `MAX_CONCURRENT_ASKS` caps parallel use.
- Hosted model ids and tool-calling quality vary; I have not verified a hosted model here (no key in this environment). Only Ollama (native and via its OpenAI-compatible `/v1` endpoint) has been checked with `check_llm` and the eval.

## Deployment

`docker compose up -d --build` is the local setup. For a server, use the production override:
```bash
cp .env.example .env        # set CLICKHOUSE_PASSWORD, EXPLORER_PASSWORD, LLM_BASE_URL, LLM_MODEL, LLM_API_KEY
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```
It sets `APP_ENV=production` (the backend **refuses to start** with the default passwords or an incomplete hosted-LLM config), JSON logs, a hosted LLM (Ollama only with `--profile local-llm`), and publishes only the web port (`WEB_PORT`, default 8080); ClickHouse, ElasticMQ and the API are internal. `docker compose config` fails early if a required variable is missing. Put TLS in front (a reverse proxy or load balancer); the backend trusts `X-Forwarded-*`.

**Single VM, step by step** (what I verified locally with test secrets on 2026-12-08; a real hosted model was not tested, no key here):
1. A Linux VM with Docker and the Compose plugin; 4 vCPU / 8 GB RAM is comfortable without the local model (it holds ClickHouse with 3.7M trips). Open only 80/443.
2. Copy the repo, `cp .env.example .env`, set `CLICKHOUSE_PASSWORD`, `EXPLORER_PASSWORD` (long random values) and the `LLM_*` values of a hosted OpenAI-compatible model.
3. `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`. Missing secrets stop here with a clear message; default passwords make the backend refuse to start.
4. Check: `curl localhost:8080/api/ready` shows `"ready": true`, and `docker compose -f docker-compose.yml -f docker-compose.prod.yml exec backend python -m scripts.check_llm` passes.
5. HTTPS: a reverse proxy such as Caddy in front of port 8080 (`caddy reverse-proxy --from <your-domain> --to localhost:8080`).
6. Live data: `docker compose -f docker-compose.yml -f docker-compose.prod.yml run -d --rm producer --rate 10` replays the remaining 810,688 rows over about 22 hours, so reviewers see rows arriving whenever they open the link (a replay after that adds nothing: idempotent).
There is no login: anyone with the link spends the model quota (`MAX_CONCURRENT_ASKS` limits parallel use).

What is in place:
- **Health.** `/api/health` (liveness, no dependencies; used by the container healthcheck) and `/api/ready` (ClickHouse admin + read-only users and the LLM; 503 with details if any fails). The frontend waits for a healthy backend.
- **Containers.** Backend runs as uid 10001, frontend as unprivileged nginx (uid 101, port 8080). Memory limits, `restart: unless-stopped`, and graceful shutdown (uvicorn finishes in-flight answers for up to 20 s; the worker finishes its batch, and unacknowledged messages return to the queue).
- **nginx.** Config is a template (`BACKEND_URL`, `NGINX_RESOLVER`), so the image also runs outside Compose. Security headers (CSP, `nosniff`, `DENY` framing, referrer policy), gzip, immutable caching for hashed assets, no caching for `index.html`, 64 KB request limit, SSE without buffering.
- **API.** Unexpected exceptions → JSON 500 without internals (logged with trace); `/docs` disabled in production; CORS only for `CORS_ORIGINS`; ClickHouse outage → `/api/stats` 503 and `db_unavailable` in answers; queue outage → null queue depths (2–3 s timeouts so stats polling never hangs).
- **Logs.** `LOG_FORMAT=json`: one object per line (uvicorn access and error lines included) with `run_id`; each ask logs kind, status, stop reason, steps, model calls, tokens, history length and latency (also stored in SQLite, `/api/token-stats`).

Not done (would be next for a real deployment): authentication and per-user rate limits, TLS termination, multiple backend replicas (the concurrency limit and plan cache are per process, so they would need Redis or similar), a managed ClickHouse and real SQS (both already configurable by env), metrics export, and CI.

## Frontend

Single-page chat app (`frontend/src`, React + Tailwind + Recharts, no other UI dependencies):
- **Layout.** Desktop: a sidebar with "New chat", the live pipeline numbers (`/api/stats` every 3 s) and example questions. Phone: a compact top bar; live numbers open as a scrollable chip row. Uses `100dvh` and safe-area padding so the composer stays above the on-screen keyboard and home indicator. Checked headless (Edge via Playwright) at 1366×900 and 390×844: no horizontal overflow, no console errors.
- **Welcome.** What it does, clickable example questions (from `/api/about`) and an expandable list of tables, columns and limits.
- **Composer.** Grows with the text; Enter sends, Shift+Enter adds a line; Stop cancels the stream; a counter appears near the 500-character limit. Follow-ups automatically include the previous turns; "New chat" clears that context.
- **Live activity.** A "Working" pill that opens a timeline of each model decision ("Planning how to answer · chose run_sql · 4.0 s") and each tool step (tool, purpose, rows, time). Steps expand to the full SQL and the rows the model saw. It folds away when the answer is done.
- **Results.** A card per answer with a line/bar/table switch:
  - time series as an area chart, categories as rounded bars (horizontal for long names), custom tooltip;
  - series of very different scale (miles vs dollars) as small multiples, one chart each, never a second y-axis;
  - single-row answers as headline number tiles;
  - categorical colors from a palette validated for colorblind separation and contrast (`chartTheme.ts`).
- **Export.** PNG (2×, with title), SVG, CSV, or copy as tab-separated data that pastes into a spreadsheet. Copy buttons for the answer and the SQL; toasts confirm each action.
- **Feedback states.** Typing dots before the first event, a skeleton while the query runs, a streaming cursor, distinct messages for guardrail blocks, can't-answer, empty results, stopped, and each error code. Retryable errors (rate limit, timeout, network, busy, database unavailable) get "Try again".
- **SQL.** "SQL behind this answer" with Copy and Edit & run (same guardrails).

## Cost and scale notes

**Tokens per question.** These are the model server's own counts (Ollama `prompt_eval_count`/`eval_count`), logged per question in SQLite (`GET /api/token-stats`). Measured on 2026-12-08 over the scored eval with prompt v8 (31 cases × 3), the live UI check and the cache pairs below; the final v9 prompt adds a few dozen tokens (eval mean 3,806 → 3,837 per model-backed question) (`docs/evidence/token_stats.txt`): **3,477 input + 181 output ≈ 3,660 tokens per answered question (cold, 2.1 model calls)**.

| | questions | prompt | completion | model calls |
|---|---|---|---|---|
| Answered, cold | 82 | 3,477 | 181 | 2.13 |
| Answered, plan-cache hit | 5 | 504 | 37 | 1.0 |
| Can't answer | 18 | 4,296 | 46 | 2.0 (prose reply → structured-output retry) |
| Small talk ("Hi", "what can you do?") | — | 0 | 0 | 0 (fixed reply from the catalog) |

The planning prompt (system prompt with schema, data notes and SQL rules, plus tool schemas) is now about 2,100 tokens per call, up from about 1,100 before this iteration. Every added rule came from a failing eval case, so it is the price of the accuracy gains; it is also the main cost lever.

**One change that cuts cost without hurting quality: the plan cache** (`backend/app/storage/plan_cache.py`). It maps a normalized question to the validated SQL and chart spec, keyed by model and prompt version.
- Only the *plan* is cached. The SQL re-runs on every ask, so answers still include the latest streamed rows; quality is unchanged for repeated questions. Follow-up questions are never cached (their meaning depends on the conversation).
- Measured on 4 single-query questions asked twice: **≈ 3,006 → 548 tokens per question (−82%)**, latency 15.9 s → 4.0 s on average, 1 model call instead of 2.
- Blended saving depends on the repeat rate. At an *assumed* 30% repeat rate: 2,585 input + 138 output tokens per question (−26% input).
- Next lever, not implemented or measured: send only the tables, columns and rules relevant to the question.

**Monthly cost for 1M questions.** Formula: `1M × (in_tokens × in_price + out_tokens × out_price) + fixed infra`. Volume: 3.48B input + 0.18B output tokens/month, or 2.59B + 0.14B with 30% cache hits.

| Scenario (*assumed* prices per 1M tokens) | No cache | 30% plan-cache hits |
|---|---|---|
| Small hosted model, $0.10 in / $0.40 out | ≈ $420 | ≈ $314 |
| Mid-tier hosted model, $3 in / $15 out | ≈ $13,146 | ≈ $9,825 |
| Self-hosted 7B (this setup) | ≈ GPU hours: 1M q/month ≈ 0.39 q/s on average. In the final eval a model-backed question took a median 12.7 s *sequentially* (Ollama in Docker on a laptop GPU, no batching). Batched serving (vLLM) throughput was **not measured**. | |

Fixed infrastructure (*assumed*, AWS on-demand order of magnitude):
- ClickHouse node + API/worker containers: ~$200–400/month.
- SQS at 500 rows/s in 50-row messages ≈ 26M messages/month × ~2–3 requests ≈ 55–80M requests. At $0.40 per million that is ~$22–32/month; batch send/delete would cut it ~10×.
- DB cost per question is negligible: the canonical queries take 6–46 ms.

**What breaks first at 100×**
1. **Ingestion rate (50k rows/s) breaks first.** Measured: one worker drains ~2.2k rows/s (100k rows in ~45 s), because it does one ~20 ms insert per 50-row message. 100× would need ~23 workers, and the resulting ~1,000 small inserts/s would trigger ClickHouse "too many parts".
   *Change:* accumulate many messages into one insert (e.g. 50k rows or 1 s windows) or use `async_insert`; use SQS batch APIs; run more worker replicas; at that rate consider Kinesis/Kafka.
2. **Data volume (~370M rows/month).** `FINAL` scans grow linearly. The raw queries would go from ~40–55 ms to several seconds and start hitting the 10 s cap for LLM queries. The full-recompute refresh (~0.1 s now) would take tens of seconds.
   *Change:* incremental rollups (AggregatingMergeTree) fed by deduplicated data (dedup at ingest, or refresh only recent partitions); daily partitions with `do_not_merge_across_partitions_select_final`; expose rollups to the LLM; shard.
3. **Question volume.** A single Ollama instance serves requests one at a time.
   *Change:* batched inference server or hosted API, the plan cache, a smaller model for routing or refusals.

## What I'd do with more time

- Batch inserts across messages; add worker metrics (Prometheus) and alert on DLQ depth.
- Data quality: a `suspicious` flag (zero duration, > 100 mi, passenger 0) instead of keeping those rows unflagged; allowed-value checks on codes (`payment_type`, `vendor_id`, `store_and_fwd_flag`) and per-component negative amounts; zone IDs checked against the lookup table; a `DateTime('America/New_York')` column for datasets that span a DST change; tests for redrive and loader crash recovery.
- Expose `trips_hourly` to the LLM for coarse questions (cheaper and faster), with the staleness labeled in the answer.
- Schema-trimming prompt; semantic (embedding) plan cache instead of exact normalized match.
- Run the scored eval against a hosted model and compare with the local 7B model; add more reference-checked questions.
- Voice questions (speech-to-text): a mic button in the ask box. Preferred: a local Whisper model (e.g. faster-whisper or whisper.cpp in its own container, behind a `/api/transcribe` endpoint), so it stays free and audio never leaves the machine. Quick option: the browser's Web Speech API, but some browsers send audio to their vendor's servers and support varies. The transcript fills the ask box for the user to check or edit before sending, so a misheard word never runs as a query; then the normal guardrailed pipeline runs unchanged.
- Auth and per-user rate limiting on `/api/ask`; a hosted deployment (single VM with the production Compose override, or ECS + real SQS); dark mode.

## Repo layout

Three deployable services (ingestion, backend, frontend), each with its own Dockerfile and dependencies, plus shared infra and tests. Inside each service, code is grouped by responsibility: entry points stay thin, I/O sits behind small client/adapter modules, and pure logic (rules, guardrails, prompts, reducers) has no I/O so it is unit-tested directly.

```
infra/
  clickhouse/init/        01_schema.sql · 02_rollup.sql (hourly MV) · 03_users.sh (read-only user)
  elasticmq/              queue + DLQ (maxReceiveCount 5)
ingestion/ingestion/      Python package `ingestion` (see ingestion/README.md)
  loader/ producer/ worker/ redrive/ reconcile/   one package per stage, `python -m ingestion.<stage>`;
                          stages never import each other
  data/                   pure domain: schema · validation (shared rules) · split (history/stream) · message (queue contract)
  adapters/               all I/O: source_files · clickhouse (every table read/written) · sqs (`Queue`)
  config.py               env config grouped by area (source, clickhouse, queue, worker)
  utils/retry.py          exponential backoff with jitter
backend/app/              FastAPI package `app` (see backend/README.md)
  main.py                 app wiring only
  api/                    one router per resource: ask (SSE, concurrency limit) · about · health (/health, /ready) · stats · queries
  agent/                  pipeline (small talk / cache / user SQL / agent) · conversation (small talk, history)
                          · loop (bounded agent) · events (SSE contract) · tools · models · prompts · observation
                          · execution (guardrails + read-only run) · grounding (number check) · charts · state · deps
  sql/                    catalog (exposed schema) · guardrails (SQLGlot) · queries (3 canonical)
  clients/                llm/ (provider interface · ollama · openai_compat · http retries) · clickhouse · sqs
  storage/plan_cache.py   SQLite plan cache + question/token log
  services/stats.py       live pipeline stats
  core/                   config (pydantic-settings) · logging
  utils/serialization.py  ClickHouse values → JSON
backend/scripts/          benchmark.py · evaluate.py · check_llm.py
frontend/src/             app/ · api/ · features/{ask,results,stats} · components/ui/ · lib/ · types/ (events.ts = SSE contract)  (see frontend/README.md)
docker-compose.yml        local stack · docker-compose.gpu.yml (NVIDIA for Ollama) · docker-compose.prod.yml (production override)
ARCHITECTURE.md           Mermaid source of the architecture and sequence diagrams (paste into Lucidchart)
tests/
  unit/backend/           agent loop · pipeline · conversation · providers · parts · guardrails (fakes via AgentDeps)
  unit/ingestion/         validation · data · worker · producer (recorded-output regression) · reconcile/redrive
  integration/            ingestion pipeline · queries · security · api (needs the stack)
  support/                shared fakes and helpers (agent harness, fake Queue/ClickHouse, sample rows, SSE client)
pyproject.toml            pytest + ruff config · .env.example: every setting with its default
```

**Where to start for a change:** each service README has a "where to change things" table: `ingestion/README.md` (rules, stages, faults, retries, reconciliation), `backend/README.md` (agent tools and loop, prompts, guardrails, endpoints), `frontend/README.md` (features, UI primitives).

Design choices that keep it easy to change:
- **Independent parts:** ingestion stages share only `data/` (pure) and `adapters/` (I/O) and never import each other; the agent gets its LLM and database through `AgentDeps`; frontend features share only `components/ui`, `lib` and `types`. Changing one stage, the agent loop or one UI feature doesn't require reading the others.
- **One source of truth per concept:** trip schema (`ingestion/data/schema.py`), data-quality rules (`data/validation.py`), exposed tables (`backend/app/sql/catalog.py`, used by both the prompt and the guardrails), settings (`core/config.py`, `ingestion/config.py`).
- **Dependency injection where it matters:** the agent receives its LLM and query runner as `AgentDeps`, so tests script the model and database without monkeypatching, and swapping the model provider touches one place.
- **Failure handling in one place:** `agent/execution` maps every query error to `invalid_query` / `query_timeout` / `unsafe_query` / `db_unavailable`, used by both the agent loop and user-edited SQL; `clients/llm/http` maps provider errors to `llm_*` codes.
- **Frontend state flows one way:** `useAsk` streams events into a pure `applyEvent(turn, event)` (dedupe by event id, upsert steps by id); components only render.
