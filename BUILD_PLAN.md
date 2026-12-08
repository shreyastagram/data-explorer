# BUILD_PLAN — Data Explorer

Status legend: ✅ done+verified · 🟡 in progress · ⬜ todo

## Requirements tracker

| # | Requirement | Status | Evidence / notes |
|---|---|---|---|
| P1.1 | Initial load ≥1M rows | ✅ | 2,881,976 rows (pickup < 01-25) in ~6 s; 32,225 rejected w/ reason |
| P1.2 | Producer: configurable rate, small batches, dups + malformed | ✅ | full replay 810,688 rows @ 500/s in 1,621 s; dup/resend/malformed/poison flags |
| P1.3 | Worker SQS → ClickHouse | ✅ | measured ceiling ≈2.2k rows/s/worker |
| P1.4 | Retries w/ backoff | ✅ | in-proc 3× exp+jitter; SQS visibility 10 s·2^(n-1); CH 20 s outage → recovered on receive #2 |
| P1.5 | DLQ | ✅ | redrive maxReceiveCount=5; DLQ held only poison msgs after outage; `ingestion.redrive` |
| P1.6 | Idempotency | ✅ | trip_id MATERIALIZED hash + ReplacingMergeTree + `trips` FINAL view + dedup token=MessageId; integration test; source has 0 exact-dup valid rows |
| P1.7 | Bad rows rejected, stream continues | ✅ | `rejected_rows` (reason, payload; ReplacingMergeTree so repeats collapse) |
| P1.9 | Reconciliation | ✅ | `ingest_log` per message + `ingestion.reconcile`: clean-volume full replay → 3,684,736 = every distinct valid source trip [OK]; 8,170 injected bad copies all rejected; report flags test-touched DBs (`docs/evidence/reconcile.txt`) |
| P1.8 | Boto3, AWS-ready | ✅ | endpoint only via `SQS_ENDPOINT_URL` |
| P2.1 | DB choice + limits | ✅ | README |
| P2.2 | 3 queries | ✅ | `backend/app/sql/queries.py`, `/api/queries/{name}` |
| P2.3 | Optimize one, before/after | ✅ | Q2 41 ms/4.06M rows/96 MB → 6 ms/124k/8.4 MB at 3.68M trips (2026-12-08, fresh volumes) (refreshable rollup MV) `docs/evidence/benchmark.md`; raw = optimized test |
| P3.1 | Tool calling + structured output | ✅ | bounded agent loop: run_sql(need_followup)/final_answer/cannot_answer; text-JSON tool-call parse; `format` fallback |
| P3.2 | Execute + summarize | ✅ | streamed; empty result skips LLM; coded columns labeled server-side |
| P3.3 | Guardrails | ✅ | SQLGlot (38 tests) + CH read-only user w/ grants + constraints (integration tests) |
| P3.4 | Clear failure responses | ✅ | unsafe (ends run, never fed back) / errors fed back as observations / hard stops → best-effort answer / cannot_answer / llm_* codes with retryable flag / db_unavailable stops at once |
| P3.5 | Conversation + follow-ups | ✅ | small talk without model/SQL (`agent/conversation.py`); `reply` tool; history (3 turns) → follow-ups adapt earlier SQL; follow-ups never cached |
| P3.6 | Real-time SSE activity | ✅ | typed contract `agent/events.py` ↔ `types/events.ts`; run/activity/step(running→outcome, preview)/result/token/error/done; SSE ids + dedupe; pings; contract-validated in tests |
| P3.7 | Hosted LLM option | ✅ code / ⬜ key | `clients/llm/` Ollama + OpenAI-compatible (retries, error codes, streaming usage); `scripts.check_llm`; hosted model not verified (no key) |
| P3.8 | Scored real-model eval | ✅ | `scripts/evaluate.py`: 31 cases × 3 runs, reference SQL checks, grounding + filter-leak checks; `docs/evidence/eval_baseline.txt` → `eval_final.txt` |
| P4 | Frontend | ✅ | revamped SPA: sidebar/mobile layout, live timeline, area/bar/small multiples/KPI, PNG/SVG/CSV export, toasts; Playwright (Edge) at 1366×900 + 390×844, 0 console errors, no overflow |
| P6 | Production readiness | ✅ | non-root images, healthchecks, `/api/health` + `/api/ready`, prod compose override (secrets required, internal ports, JSON logs), fail-fast config, concurrency 429, graceful shutdown, nginx template + security headers |
| P5 | Cost & scale | ✅ | measured tokens `docs/evidence/token_stats.txt`; README |
| S | README ✅ · demo video / hosted deploy ⬜ | 🟡 | video, hosted LLM key and deploy target need the user |

## Architecture

```
producer ──SQS(ElasticMQ)──> worker ──> ClickHouse <── backend(FastAPI) <──SSE── frontend(nginx+React)
 parquet     trips-ingest      │  ▲          ▲  │            │
             └─DLQ (5 recv)    │  └ retry    │  └ read-only user        └─ LLM provider (Ollama | OpenAI-compatible)
loader (one-shot: download parquet+zones, initial load ≤ cutoff)          └─ SQLite (plan cache, token log)
```

## Key decisions

- **ClickHouse**: columnar, vectorized scans of millions of rows in ms; high-rate batched inserts; SQL dialect LLMs know; built-in read-only users + per-query limits. Limits: no row-level upserts (dedup is eventual via merges → need `FINAL`), small frequent inserts create parts (batch them), weak joins vs OLTP.
- **Idempotency**: `trip_id = cityHash64(all source columns)` MATERIALIZED in DB (single definition). `ReplacingMergeTree` with `trip_id` in sort key; exposed view `trips` = `trips_raw FINAL`. Plus `insert_deduplication_token = SQS MessageId` so redelivered messages are no-ops.
- **Validation** (one implementation, `ingestion/ingestion/data/validation.py`): per-row type coercion (stream JSON) → vectorized PyArrow rules shared by loader and worker. Rejects: pickup outside data month, dropoff<pickup, duration>24h, distance <0 or >1000mi, negative fare/total, location ∉ 1..265, unparseable fields. Kept: zero distance, null passenger_count/ratecode (real data).
- **Split**: initial load = pickup < `INITIAL_CUTOFF` (2026-01-25); producer streams rows ≥ cutoff.
- **Time**: naive NYC wall-clock stored as-is (CH server UTC → `toHour` = NYC hour); offset timestamps converted to America/New_York first. Jan has no DST.
- **Queries**: Q2 groups by location_id then names (zone names repeat: Corona 56/57), revenue = total_amount excluding payment_type 3/4 (`REVENUE_SQL`, −1.06%, ranking unchanged); Q3 `WITH FILL` for missing days + `partial` flag.
- **Guardrails** defense in depth: SQLGlot (single SELECT, allowlisted tables/columns, denied functions, forced LIMIT) + ClickHouse user `explorer` (readonly, SELECT grants only on exposed objects, `max_execution_time`/`max_result_rows` constraints).
- **LLM**: Ollama `qwen2.5-coder:7b` (tool calling) in a bounded agent loop, plain Python (no LangChain/LangGraph). One-shot by default (`need_followup=false`); max 4 decisions, 12k prompt-token budget, 600 s deadline, duplicate-query stop; compact CSV observations (10 rows); `num_predict` caps. Unsafe SQL → run ends, never fed back. Errors → fed back as observations. Hard stop after a success → best-effort answer. Plan cache stores single-query answers only.

- **Optimization**: refreshable MV `trips_hourly` (REFRESH EVERY 30 s from `trips_raw FINAL`), not insert-triggered MV (would count dups). Refresh 75–107 ms.
- **Plan cache** (SQLite): caches validated plan only, SQL re-runs → live data. Cache hit −61% tokens.
- **Conversation**: deterministic small-talk replies (no model call) for greetings/help; everything else goes to the agent, which may `reply` in words but never with numbers (a `reply` after a query shows the query result instead).
- **Streaming contract**: events emitted when work happens; `activity`/`step` are upserts by id; client dedupes by SSE id; incomplete stream → retryable network error.
- **Provider layer**: neutral message format inside the agent, converted per provider; retries only on 429/5xx with a Retry-After cap; secrets as `SecretStr`.
- **Eval-driven prompt changes**: every SQL/summary rule added in this phase came from a failing eval case (fare column, busiest day, pickup vs drop-off, display numbers, ratios in SQL, N-hour buckets, average per day).
- **Code labels**: `sql/catalog.label_codes` maps payment_type/ratecode_id/vendor_id after execution (model mislabeled them via prompt-only).

## Test evidence
- Unit 249 ✅ (`tests/unit`, 2026-12-08). Integration 18 ✅ (`tests/integration`, stack up, 2026-12-08 after the demo recording).
- Scored eval (real model, cache off): baseline 75/84 → final **93/93**, 0 filter leaks, 3 answers with an unverified number (`docs/evidence/eval_baseline.txt`, `eval_final.txt`).
- Live UI check (Playwright Edge, real model): greeting, 2-hour question (12 rows, `intDiv` SQL in the step), follow-up (12 rows), Jan 10 = 143,992, CSV export, mobile 390 px without overflow; 0 console errors.
- Fresh-volume reconcile: EVIDENCE clean, 3,684,736 trips, DLQ 0 (`docs/evidence/reconcile.txt`). Benchmark re-run (`benchmark.md`); tokens re-measured (`token_stats.txt`).

## Gotchas
- Tests use `--import-mode=importlib` (pyproject) so test files can share names across folders; shared helpers live in `tests/support`.
- Integration tests write to the same DB (they insert a `taxi.test_runs` marker; reconcile then prints NOT CLEAN). Evidence comes from a fresh `clickhouse-data` volume, reconciled before running the suite.
- Init SQL only runs on an empty volume: schema changes of 2026-12-08 (no TTL, `test_runs`, revenue in rollup) need `docker volume rm data-explorer_clickhouse-data` on existing installs.
- `docs/evidence/eval_baseline.txt` is prompt v7, `eval_final.txt` is v9 (v8 also scored 93/93; v9 adds code-computed extremes for the summary); `ai_data_notes_check.txt` is the v7 dataset-notes check. Older eval logs were moved out of the repo.
- `tests/integration/conftest.py` sets env defaults before importing `ingestion` (its config is read at import).
- qwen2.5-coder emits tool calls as plain JSON content → parsed in `agent/tools.parse_text_tool_call`.
- qwen2.5-coder always set a required `final` flag to false → flag inverted to optional `need_followup` (default false). After a tool result it echoed the result instead of calling a tool → every observation ends with an explicit "Next:" line.
- Caching a multi-step answer baked in step-1 values (zone 237) and lost context in the summary → cache only single-query answers.
- Playwright needs `bypass_csp=True`: the nginx CSP blocks its injected `eval` (the CSP is working as intended).
- Windows: `Toast.tsx` and `toast.ts` clash (case-insensitive FS) → context lives in `toastContext.ts`.
- Git Bash rewrites `/state`-style container paths → `MSYS_NO_PATHCONV=1` for `docker compose run ... chown`.
- Backend now runs as uid 10001: an old root-owned `backend-state` volume needs `chown -R 10001 /state` (or a fresh volume).
- The 7B model follows concrete SQL patterns far better than abstract rules (avgIf(1, …) for "average per weekday" until given the exact shape); a rule example can over-apply ("by hour" became 2-hour buckets) → always re-run the whole eval.
- Edge returns a Promise from `scrollIntoView` → never return it from `useEffect`.
- Python `open()` on Windows defaults to cp1252 → pass `encoding="utf-8"`.
- `ollama-pull` hit transient DNS errors → `restart: on-failure`.
- nginx must re-resolve `backend` (resolver 127.0.0.11 + variable proxy_pass) or it 502s after backend recreate.
- LLM latency per answered question: CPU ~140 s, Docker GPU 12–14 s, host GPU ~6 s.
- pyarrow `Table.cast` doesn't enforce non-nullable fields (source has 0 such nulls today).
- Worker container has no `/data` mount → run `reconcile` in the producer container (rebuild it: `--profile stream build producer`).

## Progress log
- 2026-12-04: baseline complete end-to-end (all P1–P5). Fresh-volume first run verified; bundled CPU + GPU Ollama verified; full-stream count = 3,684,736 = expected.
- 2026-12-08: data-correctness fixes from the audit: (1) producer sends corrupted copies as extra messages, originals always delivered (fixture re-recorded: same 43 corruptions/28 poison in the same order, 400/400 rows now delivered vs 357); reconcile expects every distinct valid source trip. (2) revenue = total_amount excl. payment_type 3/4 (compared: $109,892,432.80 → $108,729,233.11, 42,507 trips, ranking unchanged) in Q2, rollup, catalog. (3) dataset notes in the SQL prompt; summary gets only SQL-relevant notes; explicit revenue + zone-grouping SQL rules; PROMPT_VERSION v7 (live check: 7/7 correct SQL after 3 prompt iterations; first iteration ignored the notes). (4) rejected_rows TTL removed. (5) `taxi.test_runs` marker + EVIDENCE line in reconcile. Clean-volume replay: trips 3,676,651 (test-touched, before) → 3,684,736 (after) = source; all 31 days equal the source. Benchmark re-run.
- 2026-12-08: ingestion re-architecture (behaviour unchanged): one package per stage (loader/producer/worker/redrive/reconcile, `__main__` entry points, same `python -m` commands); pure `data/` (schema, validation, split, message contract) vs all-I/O `adapters/` (source_files, clickhouse incl. load_log/zones, sqs `Queue`); sectioned config; stages never import each other. Producer split into options/stream/faults/replay; worker into processor/handler/consumer; reconcile into expected/actual/report (pure). Verified: producer output identical to the pre-refactor recording (101 messages, now a regression test); old vs new reconcile report identical on the live DB; 156 unit + 14 integration pass; loader/worker/producer/reconcile run in rebuilt images. Added ingestion/README.md and backend/README.md ("where to change things").
- 2026-12-08 (production check): prod override started from a clean copy with test secrets and an unreachable placeholder model: only the web port published, ClickHouse/ElasticMQ/API internal, no Ollama, `/api/ready` 503 with the reason, FastAPI docs off, security headers present, key never in logs or `/api/about`, default passwords → backend refuses to start. Fixed: uvicorn access/startup lines were plain text in JSON mode.
- 2026-12-08 (first-run check): clean copy of the repo (only files git would commit) started with the README commands on new volumes: build + start < 1 min with cached images, loader 2,881,976 rows in 4.6 s, model pull ~19 min, stream + replay idempotent (2,911,653 = uniqExact(trip_id)), DLQ 0, full Playwright check passed on GPU. Fixed what it found: asking during the model download returned a non-retryable 404 → now `llm_unavailable` + Try again; CPU first question timed out at 300 s (model load) → `LLM_TIMEOUT_S` 600, `AGENT_DEADLINE_S` 900, `OLLAMA_KEEP_ALIVE=1h` (CPU measured 82–209 s per new question); ClickHouse/ElasticMQ had no restart policy (stayed down after a Docker engine restart); footer claimed "showing the latest result" with no result; `.gitignore` `data/` hid the `ingestion/data` package. Prompt v9: highest/lowest computed in code (the model mislabelled the peak 2-hour bucket); eval 93/93 again. Added `ARCHITECTURE.md` (Mermaid, for Lucidchart) and Mermaid diagrams in the README.
- 2026-12-08 (final iteration): provider layer (Ollama + OpenAI-compatible), typed SSE contract with real activity/step events, conversation (small talk, `reply`, follow-ups with history), scored eval `scripts/evaluate.py` driving prompt v8 (75/84 → 93/93; fixed the reported "by 2 hours" failure), deterministic number check after each answer, failure paths (llm_error, db_unavailable at once, 503 stats, 429 busy), production readiness (non-root, healthchecks, prod compose, fail-fast config, JSON logs), frontend revamp (chat layout, live timeline, small multiples, KPI tiles, PNG/SVG/CSV export, mobile). Data reset from fresh volumes, full stream replay, reconcile clean. Docs and evidence refreshed; superseded files moved out of the repo (`../rea-extras/`).
- 2026-12-08: repo restructure (behaviour unchanged): backend split into api/agent/sql/clients/storage/services/core/utils; agent split into pipeline/loop/tools/models/prompts/observation/execution/charts/state/deps with `AgentDeps` injection; ingestion into config/data/adapters/utils + thin jobs; frontend into app/api/features/components/ui/lib/types with `useAsk` + pure `applyEvent`; tests mirror the code with `tests/support`; init scripts renumbered 01-03; `.env.example`; `pyproject.toml` (pytest + ruff). Verified: 98 unit + 14 integration pass, ruff + oxlint clean, all images rebuilt, loader/worker/producer/redrive/reconcile run, UI checked (multi-step trace, chart + table toggle).
- 2026-12-08: bounded agent loop (run_sql need_followup / final_answer / cannot_answer), compact observations, hard stops with best-effort answers, num_predict caps, single-query-only plan cache, UI step trace. Eval on real model: 9/9 answered (2 multi-step), 4/4 refused (`eval_agent.txt` (superseded, moved to `../rea-extras/`)). 98 unit + 14 integration pass.
- 2026-12-07: data-quality audit fixes: Q2 grouping by ID, Q3 fill/partial, tz conversion, rejected_rows dedup, ingest_log + reconcile. Fresh CH volume + full faulty replay reconciled exactly; benchmark re-run; 92 tests pass.

- 2026-12-08 (demo video): narrated 4:35 walkthrough recorded from the real app with Playwright (CDP screencast, 1080p), narration via the local Windows SAPI voice, edited with FFmpeg; model waits sped up with an on-screen label. Output and scripts outside the repo in `../rea-extras/video/`. Found and fixed while recording: (1) the shared ClickHouse client sent a session id, so concurrent requests (stats polling + a question) failed with "concurrent queries within the same session" (23 of 32 with 8 threads) → `autogenerate_session_id=False`, integration test `test_backend_concurrency.py`; (2) a request to change data ("DROP TABLE trips") got a model-written, misleading refusal → deterministic read-only refusal before any model call, `stop_reason` "blocked", own callout in the UI; (3) blocked user SQL had an empty `stop_reason`.

## Remaining / next
- User: optional hosted LLM key (`.env` + `scripts.check_llm`), deploy (README "Deployment"); demo video done (`../rea-extras/video/`), pick final project name, first commit (everything is local, nothing pushed).
- Improvements (later): batch inserts across messages, expose rollup to LLM, schema trimming, semantic cache, eval against a hosted model.
- Voice input (later): mic button → local Whisper container (`/api/transcribe`), Web Speech API as quick fallback; transcript goes into the ask box for review before sending. No paid STT API.
- Data-quality (deferred): suspicious flag tier, code allowed-values, per-component negative checks, zone lookup check, DST-aware column, redrive/loader-crash tests.
