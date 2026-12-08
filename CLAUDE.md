# Agent harness — Data Explorer

Ask NYC taxi data in plain English → SQL (LLM) → chart + streamed summary, while a live stream inserts rows.
Read `BUILD_PLAN.md` first: requirements tracker, decisions, progress, next steps. Update it when you finish a unit of work. Diagrams: `ARCHITECTURE.md` (keep in sync with the README copies).

## Layout (full tree in README "Repo layout")
- `infra/` — ClickHouse init (`01_schema`, `02_rollup`, `03_users`), ElasticMQ queue config.
- `ingestion/ingestion/` — one package per stage (`loader/`, `producer/`, `worker/`, `redrive/`, `reconcile/`, each with `__main__`); shared `data/` (pure: schema, validation, split, message contract), `adapters/` (all I/O: source_files, clickhouse, sqs `Queue`), `config` (by area), `utils/retry`. Stages never import each other. Details: `ingestion/README.md`.
- `backend/app/` (details: `backend/README.md`) — `main` (wiring) · `api/` (routers: ask, about, health, stats, queries) · `agent/` (pipeline, conversation, loop, events, tools, models, prompts, observation, execution, grounding, charts, state, deps) · `sql/` (catalog, guardrails, queries) · `clients/` (`llm/` providers: ollama, openai_compat; clickhouse, sqs) · `storage/plan_cache` · `services/stats` · `core/` (config, logging) · `utils/`. `backend/scripts/` (benchmark, evaluate, check_llm).
- `frontend/src/` — `app/` · `api/` · `features/{ask,results,stats}` · `components/ui/` · `lib/` · `types/` (`events.ts` mirrors `agent/events.py`).
- `tests/unit/{backend,ingestion}`, `tests/integration` (needs `docker compose up`), `tests/support` (shared fakes/helpers).

## Commands
- Run all: `docker compose up -d --build`; stream: `docker compose run --rm producer --rate 500`.
- Unit tests (host): `.venv/Scripts/python -m pytest tests/unit -q`.
- Integration: `.venv/Scripts/python -m pytest tests/integration -q` (stack running).
- Lint: `.venv/Scripts/python -m ruff check backend ingestion tests`; `cd frontend && npm run lint`.
- Frontend: `cd frontend && npm run build` (type-checks).
- Real-model eval: `docker compose exec -e PLAN_CACHE_ENABLED=false backend python -m scripts.evaluate --runs 3`; provider check: `docker compose exec backend python -m scripts.check_llm`.
- Production-style: `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build` (needs real secrets in `.env`).
- Reconcile: `docker compose run --rm --no-deps --entrypoint python producer -m ingestion.reconcile` (rebuild first: `docker compose --profile stream build producer`).

## Conventions
- Put code where its responsibility lives: I/O in `clients/`/`adapters/`, pure logic elsewhere; entry points (jobs, routers, `App.tsx`) stay thin.
- One source of truth: trip schema `ingestion/data/schema.py`, rules `ingestion/data/validation.py`, exposed tables `backend/app/sql/catalog.py`, settings in `core/config.py` / `ingestion/config.py` (+ `.env.example`), SSE events `backend/app/agent/events.py` (change `frontend/src/types/events.ts` with it).
- Only `clients/llm/` knows the model provider; secrets are `SecretStr` and never reach the frontend, logs or `/api/about`. Bump `PROMPT_VERSION` (`storage/plan_cache.py`) when prompts/tools change.
- Prompt changes are checked with `scripts.evaluate` (3 runs) before and after; keep the results in `docs/evidence/`.
- Agent tests inject fakes via `AgentDeps` (`tests/support/agent.py`); ingestion logic takes its I/O as arguments and tests use `tests/support/fakes.py`. No monkeypatching of modules (only `time.sleep` is stubbed in retry tests).
- Producer output is locked by `tests/unit/ingestion/fixtures/producer_seed7.json`; changing fault RNG order means re-recording it deliberately.
- Tailwind only, no custom CSS beyond `@import "tailwindcss"`. Reusable UI goes in `components/ui/`.
- Config via env vars only (12-factor); AWS endpoint optional → real AWS when unset.
- No paid APIs. Never fabricate benchmarks/tokens — numbers in README come from scripts/logs.
- Keep it simple: no frameworks beyond the agreed stack; no extra abstractions.
- Don't name any company/person from the assignment in code or docs.
