# Architecture diagrams

Mermaid source for the diagrams in the README. Each block is self-contained: paste it into Lucidchart's Mermaid import (or any Mermaid editor) as is. GitHub renders them inline.

1. [System architecture](#1-system-architecture): every container and how data moves between them.
2. [Ingestion sequence](#2-ingestion-sequence): one stream message from the producer to ClickHouse, with retries and the DLQ.
3. [Question sequence](#3-question-sequence): one question from the browser to the streamed answer.
4. [Agent decision flow](#4-agent-decision-flow): how a question is routed and when the run stops.
5. [ClickHouse objects](#5-clickhouse-objects): tables, views, the rollup and who can read what.

## 1. System architecture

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

## 2. Ingestion sequence

```mermaid
sequenceDiagram
    autonumber
    participant P as producer
    participant Q as SQS trips-ingest
    participant W as worker
    participant C as ClickHouse
    participant D as SQS trips-ingest-dlq

    P->>Q: SendMessage, 50 rows (some duplicated, resent or corrupted)
    loop long polling
        W->>Q: ReceiveMessage
        Q-->>W: message with ApproximateReceiveCount
        W->>W: decode JSON, coerce types, apply validation rules
        alt undecodable message (poison)
            W->>Q: ChangeMessageVisibility 0, so it is retried at once
            Note over Q,D: after 5 receives SQS moves it to the DLQ
        else decoded
            W->>C: INSERT valid rows into trips_raw (insert_deduplication_token = MessageId)
            W->>C: INSERT bad rows into rejected_rows (reason and payload)
            W->>C: INSERT counts into ingest_log
            alt inserts succeed
                W->>Q: DeleteMessage
            else ClickHouse keeps failing
                W->>W: 3 in-process attempts, exponential backoff with jitter
                W->>Q: ChangeMessageVisibility 10 s x 2^(receive - 1), at most 15 min
                Note over Q,D: still failing after 5 receives, the message goes to the DLQ
            end
        end
    end
    Note over C: trip_id = cityHash64 of all 20 source columns. A replayed or resent row has the same trip_id. ReplacingMergeTree and the trips view (FINAL) keep one copy.
```

## 3. Question sequence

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

## 4. Agent decision flow

```mermaid
flowchart TD
    Q["Question (plus last 3 turns)"] --> ST{"Greeting, thanks or help?"}
    ST -->|"yes"| R1["Fixed reply from the catalog, 0 tokens"]
    ST -->|"no"| US{"User edited the SQL?"}
    US -->|"yes"| GV
    US -->|"no"| PC{"Plan cache hit, not a follow-up?"}
    PC -->|"yes"| EX
    PC -->|"no"| LP["Model chooses a tool"]
    LP -->|"run_sql"| GV{"Guardrails"}
    GV -->|"unsafe"| BL["Blocked: unsafe_query, run ends, nothing executed"]
    GV -->|"invalid (syntax, unknown column)"| OB["Error returned to the model as an observation"]
    OB --> LP
    GV -->|"ok"| EX["Run on ClickHouse: read-only user, LIMIT 1000, 10 s"]
    EX -->|"database unreachable"| DU["db_unavailable, retryable, run ends"]
    EX -->|"query error"| OB
    EX -->|"rows"| NF{"Model asked for a follow-up query?"}
    NF -->|"yes"| LP
    NF -->|"no"| SUM["Stream the summary, then check its numbers"]
    LP -->|"final_answer"| SUM
    LP -->|"cannot_answer"| CA["Explain what the data cannot answer"]
    LP -->|"reply"| RP["Answer in words, no numbers"]
    LP -->|"step, token or time limit"| HS["Best-effort answer from the last result"]
    LP -->|"model unreachable or rejected"| LE["llm_error with a retry hint"]
```

## 5. ClickHouse objects

```mermaid
flowchart LR
    LD["loader"] -->|"initial load"| RAW
    WK["worker"] -->|"stream inserts"| RAW
    LD --> REJ
    WK --> REJ
    LD --> LL["load_log: rows per source file"]
    WK --> IL["ingest_log: rows per SQS message"]
    RAW["trips_raw: ReplacingMergeTree, PARTITION BY month, ORDER BY (day, pickup zone, trip_id), trip_id = cityHash64 of all columns"]
    RAW --> TV["trips: view over trips_raw FINAL, never shows duplicates"]
    RAW --> HR["trips_hourly: refreshable materialized view, every 30 s, one row per hour and pickup zone"]
    ZN["zones: 265 taxi zones"]
    REJ["rejected_rows: reason and payload of every bad row"]
    EXP["explorer user: read-only, SELECT on trips, zones and trips_hourly only"]
    EXP --> TV
    EXP --> ZN
    EXP --> HR
```
