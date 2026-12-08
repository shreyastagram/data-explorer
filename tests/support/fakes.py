"""In-memory stand-ins for the ingestion adapters (SQS Queue, ClickHouse client)."""
from __future__ import annotations


class FakeQueue:
    """Same interface as ingestion.adapters.sqs.Queue."""

    def __init__(self, messages: list[dict] | None = None):
        self.messages = list(messages or [])
        self.sent, self.deleted, self.visibility = [], [], []

    def send(self, body: str) -> None:
        self.sent.append(body)

    def receive(self, max_messages: int = 10, wait_s: int = 10) -> list[dict]:
        batch, self.messages = self.messages[:max_messages], self.messages[max_messages:]
        return batch

    def delete(self, receipt: str) -> None:
        self.deleted.append(receipt)

    def retry_after(self, receipt: str, seconds: int) -> None:
        self.visibility.append(seconds)


class FakeClickHouse:
    """Records inserts; `fail_times` makes the first N trip inserts raise (transient outage)."""

    def __init__(self, fail_times: int = 0):
        self.fail_times, self.inserts, self.rows = fail_times, [], {}

    def insert_arrow(self, table, data, settings=None):
        if self.fail_times:
            self.fail_times -= 1
            raise ConnectionError("clickhouse down")
        self.inserts.append((table, data.num_rows, settings))

    def insert(self, table, rows, column_names=None, settings=None):
        self.inserts.append((table, len(rows), settings))
        self.rows[table] = rows
