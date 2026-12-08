"""Integration tests run from the host against `docker compose up` (ClickHouse :8123, ElasticMQ :9324, API :8000).

Env defaults are set before importing `ingestion`, whose config is read at import time.
"""
import os

os.environ.setdefault("CLICKHOUSE_HOST", "localhost")
os.environ.setdefault("SQS_ENDPOINT_URL", "http://localhost:9324")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "local")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "local")
os.environ.setdefault("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "data"))

import clickhouse_connect  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.compute as pc  # noqa: E402
import pytest  # noqa: E402

from ingestion.adapters.clickhouse import ch_client  # noqa: E402
from ingestion.adapters.source_files import read_trips  # noqa: E402
from ingestion.adapters.sqs import queue_url, sqs_client  # noqa: E402
from ingestion.config import CONFIG  # noqa: E402
from ingestion.data.schema import to_json_safe  # noqa: E402
from ingestion.data.validation import apply_rules  # noqa: E402

TAIL_ROWS = 400


@pytest.fixture(scope="session")
def ch():
    return ch_client()


@pytest.fixture(scope="session", autouse=True)
def mark_test_run(ch):
    """Record that tests wrote to this database: ingestion.reconcile then reports it as NOT CLEAN evidence."""
    ch.insert("test_runs", [["tests/integration"]], column_names=["suite"])


@pytest.fixture(scope="session")
def explorer():
    """The read-only user every LLM-generated query runs as."""
    return clickhouse_connect.get_client(host="localhost", username="explorer", password="explorer", database="taxi")


@pytest.fixture(scope="session")
def sqs():
    s = sqs_client()
    return s, queue_url(s, CONFIG.queue.name), queue_url(s, CONFIG.queue.dlq_name)


@pytest.fixture(scope="session")
def tail():
    """The last rows of the month (by pickup): real data the stream would deliver anyway, so tests don't pollute.
    Returns (pickup threshold, rows as JSON-safe dicts, number of valid rows)."""
    t = read_trips()
    start, end = CONFIG.source.window
    t = t.filter(pc.less(t["pickup_at"], pa.scalar(end, pa.timestamp("us")))).sort_by("pickup_at")
    threshold = t["pickup_at"][t.num_rows - TAIL_ROWS].as_py()
    t = t.filter(pc.greater_equal(t["pickup_at"], pa.scalar(threshold, pa.timestamp("us"))))
    good, _ = apply_rules(t, start, end)
    return threshold, [to_json_safe(r) for r in t.to_pylist()], good.num_rows
