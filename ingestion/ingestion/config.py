"""Environment configuration (12-factor), grouped by the part of the pipeline that uses it.

Every value has a working default for `docker compose up`; see the repo's .env.example.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime


def month_window(month: str) -> tuple[datetime, datetime]:
    """'2026-01' → (2026-01-01, 2026-02-01)."""
    start = datetime.strptime(month, "%Y-%m")
    end = datetime(start.year + start.month // 12, start.month % 12 + 1, 1)
    return start, end


@dataclass(frozen=True)
class SourceConfig:
    """Where the trip data comes from and how it is split into history vs live stream."""
    data_dir: str = os.getenv("DATA_DIR", "/data")
    trips_url: str = os.getenv(
        "DATA_URL", "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2026-01.parquet")
    zones_url: str = os.getenv("ZONES_URL", "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv")
    month: str = os.getenv("DATA_MONTH", "2026-01")
    initial_cutoff: datetime = datetime.fromisoformat(os.getenv("INITIAL_CUTOFF", "2026-01-25"))

    @property
    def window(self) -> tuple[datetime, datetime]:
        """Valid pickup range [start, end)."""
        return month_window(self.month)


@dataclass(frozen=True)
class ClickHouseConfig:
    host: str = os.getenv("CLICKHOUSE_HOST", "localhost")
    port: int = int(os.getenv("CLICKHOUSE_PORT", "8123"))
    user: str = os.getenv("CLICKHOUSE_USER", "admin")
    password: str = os.getenv("CLICKHOUSE_PASSWORD", "admin")
    database: str = "taxi"


@dataclass(frozen=True)
class QueueConfig:
    """SQS; ElasticMQ locally. Endpoint unset → real AWS."""
    endpoint: str | None = os.getenv("SQS_ENDPOINT_URL") or None
    name: str = os.getenv("SQS_QUEUE_NAME", "trips-ingest")
    dlq_name: str = os.getenv("SQS_DLQ_NAME", "trips-ingest-dlq")
    region: str = os.getenv("AWS_REGION", "us-east-1")


@dataclass(frozen=True)
class WorkerConfig:
    insert_attempts: int = int(os.getenv("INSERT_ATTEMPTS", "3"))  # in-process retries per message
    backoff_base_s: float = float(os.getenv("BACKOFF_BASE_S", "0.5"))
    visibility_base_s: int = int(os.getenv("VISIBILITY_BASE_S", "10"))  # message-level backoff after retries
    visibility_max_s: int = 900
    receive_batch: int = 10  # SQS max
    receive_wait_s: int = 10  # long polling


@dataclass(frozen=True)
class Config:
    source: SourceConfig = field(default_factory=SourceConfig)
    clickhouse: ClickHouseConfig = field(default_factory=ClickHouseConfig)
    queue: QueueConfig = field(default_factory=QueueConfig)
    worker: WorkerConfig = field(default_factory=WorkerConfig)
    log_level: str = os.getenv("LOG_LEVEL", "INFO")


CONFIG = Config()


def setup_logging() -> None:
    logging.basicConfig(level=CONFIG.log_level, format="%(asctime)s %(name)s %(levelname)s %(message)s")
