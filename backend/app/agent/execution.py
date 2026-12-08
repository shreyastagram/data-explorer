"""Run SQL safely: guardrails → read-only execution → JSON-safe, labelled rows. Classify failures once."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from clickhouse_connect.driver.exceptions import ClickHouseError, OperationalError

from ..core.config import settings
from ..sql.catalog import label_codes
from ..sql.guardrails import InvalidQuery, validate_sql
from ..utils.serialization import jsonable_rows
from .deps import AgentDeps

QueryError = (InvalidQuery, ClickHouseError)  # fixable by the model; UnsafeQuery is never retried


class DatabaseUnavailable(Exception):
    """ClickHouse can't be reached: no SQL change can fix this, so the run stops (retryable by the user)."""
    code = "db_unavailable"


def _unreachable(e: ClickHouseError) -> bool:
    # Server-side query errors carry a "DB::Exception" body; connection/transport failures don't.
    return isinstance(e, OperationalError) and "DB::Exception" not in str(e)


@dataclass(frozen=True)
class Failure:
    code: str  # invalid_query | query_timeout | unsafe_query
    detail: str

    @property
    def blocked(self) -> bool:
        return self.code == "unsafe_query"


def classify(e: Exception) -> Failure:
    if isinstance(e, InvalidQuery):
        return Failure("invalid_query", str(e))
    msg = str(e).replace("\n", " ")
    i = msg.find("DB::Exception:")
    detail = (msg[i + 15:] if i >= 0 else msg)[:300]
    if "ACCESS_DENIED" in detail:  # DB-level permission wall: treat like unsafe
        return Failure("unsafe_query", detail)
    if "TIMEOUT_EXCEEDED" in detail:
        return Failure("query_timeout", detail)
    return Failure("invalid_query", detail)


def guard(sql: str) -> str:
    """Raises UnsafeQuery / InvalidQuery; returns SQL with LIMIT enforced."""
    return validate_sql(sql, settings.max_rows)


async def fetch(deps: AgentDeps, safe_sql: str) -> tuple[list[str], list[list]]:
    try:
        columns, rows = await asyncio.to_thread(deps.run_query, safe_sql)
    except ClickHouseError as e:
        if _unreachable(e):
            raise DatabaseUnavailable("The database is not reachable right now. Try again in a moment.") from e
        raise
    return columns, label_codes(columns, jsonable_rows(rows))


async def execute(deps: AgentDeps, sql: str) -> tuple[str, list[str], list[list]]:
    safe = guard(sql)
    return (safe, *await fetch(deps, safe))
