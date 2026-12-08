"""ClickHouse clients: `admin` for internal reads (stats, benchmarks), `readonly` for every LLM/user query."""
from functools import lru_cache

import clickhouse_connect

from ..core.config import settings


def _client(username: str, password: str):
    # One cached client is shared by request threads (stats polling, up to MAX_CONCURRENT_ASKS questions). Without a
    # session id ClickHouse accepts concurrent queries; with one it rejects them ("concurrent queries within the
    # same session": 23 of 32 failed with 8 parallel callers before this setting).
    return clickhouse_connect.get_client(host=settings.clickhouse_host, port=settings.clickhouse_port,
                                         username=username, password=password, database="taxi",
                                         autogenerate_session_id=False)


@lru_cache
def admin_client():
    return _client(settings.clickhouse_user, settings.clickhouse_password.get_secret_value())


@lru_cache
def readonly_client():
    return _client(settings.explorer_user, settings.explorer_password.get_secret_value())


def run_readonly(sql: str) -> tuple[list[str], list[list]]:
    """Execute a guardrail-approved SELECT as the read-only user with hard limits."""
    r = readonly_client().query(sql, settings={
        "max_execution_time": settings.max_execution_time_s,
        "max_result_rows": settings.max_rows,
        "result_overflow_mode": "break",
    })
    return list(r.column_names), [list(row) for row in r.result_rows]
