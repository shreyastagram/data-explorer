"""The backend shares one ClickHouse client per user across request threads (stats polling, concurrent questions).
Regression: with a session id, ClickHouse rejected most concurrent queries (23 of 32 failed with 8 threads)."""
from concurrent.futures import ThreadPoolExecutor

from app.clients.clickhouse import admin_client, run_readonly


def _run(fn) -> list[str]:
    def one(_):
        try:
            fn()
            return "ok"
        except Exception as e:  # noqa: BLE001 - the failure type is what the test reports
            return type(e).__name__
    with ThreadPoolExecutor(8) as ex:
        return list(ex.map(one, range(32)))


def test_shared_clients_accept_concurrent_queries():
    assert _run(lambda: admin_client().query("SELECT count() FROM taxi.trips")) == ["ok"] * 32
    assert _run(lambda: run_readonly("SELECT count() FROM trips")) == ["ok"] * 32
