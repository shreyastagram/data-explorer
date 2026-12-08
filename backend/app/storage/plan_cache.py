"""SQLite: plan cache (question → validated SQL + chart spec) and per-question token log.

Only the *plan* is cached, never results: the SQL re-runs on every ask so answers include the latest rows.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time

from ..core.config import settings

PROMPT_VERSION = "v9"  # bump when the prompt/tools change so old plans are not reused
_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def _db() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(settings.sqlite_path, check_same_thread=False)
        _conn.executescript("""
            CREATE TABLE IF NOT EXISTS plan_cache (
                key TEXT PRIMARY KEY, question TEXT, plan TEXT, hits INTEGER DEFAULT 0, created_at REAL);
            CREATE TABLE IF NOT EXISTS question_log (
                id INTEGER PRIMARY KEY, ts REAL, question TEXT, status TEXT, cache_hit INTEGER,
                prompt_tokens INTEGER, completion_tokens INTEGER, llm_calls INTEGER, latency_ms INTEGER, sql TEXT);
        """)
    return _conn


def _key(question: str) -> str:
    norm = re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", question.lower())).strip()
    return hashlib.sha256(f"{settings.llm_model_name}|{PROMPT_VERSION}|{norm}".encode()).hexdigest()


def get_plan(question: str) -> dict | None:
    with _lock:
        row = _db().execute("SELECT plan FROM plan_cache WHERE key = ?", (_key(question),)).fetchone()
        if row:
            _db().execute("UPDATE plan_cache SET hits = hits + 1 WHERE key = ?", (_key(question),))
            _db().commit()
    return json.loads(row[0]) if row else None


def put_plan(question: str, plan: dict) -> None:
    with _lock:
        _db().execute("INSERT OR REPLACE INTO plan_cache (key, question, plan, created_at) VALUES (?, ?, ?, ?)",
                      (_key(question), question, json.dumps(plan), time.time()))
        _db().commit()


def log_question(**row) -> None:
    with _lock:
        _db().execute(
            "INSERT INTO question_log (ts, question, status, cache_hit, prompt_tokens, completion_tokens, llm_calls,"
            " latency_ms, sql) VALUES (:ts, :question, :status, :cache_hit, :prompt_tokens, :completion_tokens,"
            " :llm_calls, :latency_ms, :sql)", {"ts": time.time(), **row})
        _db().commit()


def token_stats() -> dict:
    with _lock:
        rows = _db().execute("""
            SELECT cache_hit, count(*), avg(prompt_tokens), avg(completion_tokens), avg(llm_calls), avg(latency_ms)
            FROM question_log WHERE status = 'ok' GROUP BY cache_hit""").fetchall()
    keys = ["questions", "avg_prompt_tokens", "avg_completion_tokens", "avg_llm_calls", "avg_latency_ms"]
    return {("cache_hit" if r[0] else "cache_miss"): dict(zip(keys, [round(v or 0, 1) for v in r[1:]], strict=True)) for r in rows}
