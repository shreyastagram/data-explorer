# Backend

FastAPI package `app`: answers messages about the taxi data. Small talk gets a fixed reply. Data questions go
through a bounded tool-calling agent that writes guarded ClickHouse queries. Every step, the result, a chart spec
and the streamed answer go back as typed Server-Sent Events.

## Flow

```
POST /api/ask ─► api/ask.py (limit, SSE ids, pings) ─► agent.pipeline.ask(question, history)
                                 ├─ small talk ───────► agent.conversation (no model, no SQL)
                                 ├─ user-edited SQL ─┐
                                 ├─ plan cache hit ──┤   (skipped for follow-ups)
                                 └─ agent loop ──────┤  decide (LLM) → run_sql → observe → … → final_answer | reply
                                                     ▼
                         agent.execution: sql.guardrails → clients.clickhouse (read-only user)
                                                     ▼
                              result + chart spec → streamed answer (LLM) → done
```

Events and their order: `agent/events.py` (mirrored in `frontend/src/types/events.ts`).

## Packages

| Package | Responsibility |
|---|---|
| `main.py` | App wiring: logging, CORS, error handler, startup config check, routers |
| `api/` | One router per resource: `ask` (SSE + concurrency limit), `about`, `health` (`/health`, `/ready`), `stats`, `queries` |
| `agent/` | `pipeline` (routes a message) · `conversation` (small talk, history) · `loop` (bounded agent) · `events` (SSE contract) · `tools` · `models` · `prompts` · `observation` · `execution` (guarded run, error classification) · `charts` · `state` · `deps` |
| `sql/` | `catalog` (tables exposed to the LLM, data notes) · `guardrails` (SQLGlot) · `queries` (3 canonical queries) |
| `clients/` | All external I/O: `llm/` (provider interface, `ollama`, `openai_compat`, shared HTTP retry/error mapping), `clickhouse`, `sqs` |
| `storage/plan_cache.py` | SQLite plan cache + question/token log |
| `services/stats.py` | Live pipeline stats for the UI header |
| `core/` | `config` (pydantic-settings, env vars, secrets as `SecretStr`), `logging` (text or JSON, `run_id`) |
| `utils/` | `serialization` (ClickHouse values → JSON) |

Dependency direction: `api → agent / services → sql, clients, storage → core`. The agent receives the LLM and the
query runner through `AgentDeps`, so the loop never imports a concrete client and tests script both.

## Where to change things

| You want to… | Change |
|---|---|
| Add an agent tool | schema in `agent/tools.py`, argument model in `agent/models.py`, dispatch in `AgentRun._dispatch` (`agent/loop.py`) |
| Add or change an SSE event | `agent/events.py` and `frontend/src/types/events.ts` together (unit tests validate every emitted event) |
| Change small-talk patterns or the capability reply | `agent/conversation.py` |
| Change how numbers in answers are checked against results | `agent/grounding.py` (also used by `scripts/evaluate.py`) |
| Change loop limits or stopping rules | `core/config.py` (`agent_*`), `agent/loop.py` |
| Change what the model sees after a query | `agent/observation.py` |
| Change prompts | `agent/prompts.py` (bump `PROMPT_VERSION` in `storage/plan_cache.py`) |
| Add an LLM provider | implement `Provider` in `clients/llm/`, select it in `build_provider`; check it with `scripts.check_llm` |
| Expose a new table to the LLM | `sql/catalog.py` + grant in `infra/clickhouse/init/03_users.sh` |
| Tighten SQL rules | `sql/guardrails.py` (tests: `tests/unit/backend/test_guardrails.py`) |
| Add an endpoint | new router in `api/`, include it in `api/__init__.py` |

Tests: `tests/unit/backend/` (agent loop, pipeline, conversation, providers, guardrails; fakes in `tests/support/agent.py`).
Scripts (inside the container): `python -m scripts.benchmark`, `python -m scripts.check_llm`,
`PLAN_CACHE_ENABLED=false python -m scripts.evaluate --runs 3` (see repo README).
