"""Helpers for integration tests: polling, sending to SQS, reading the API's SSE stream."""
from __future__ import annotations

import json
import time
import uuid

import httpx
import pytest

API = "http://localhost:8000"


def wait_until(cond, timeout: float = 60, step: float = 0.5) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return False


def queue_depth(sqs, url: str) -> int:
    a = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=[
        "ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
    return int(a["ApproximateNumberOfMessages"]) + int(a["ApproximateNumberOfMessagesNotVisible"])


def send(sqs, url: str, rows: list, batch_size: int) -> None:
    for i in range(0, len(rows), batch_size):
        sqs.send_message(QueueUrl=url, MessageBody=json.dumps({"batch_id": str(uuid.uuid4()),
                                                               "rows": rows[i:i + batch_size]}))


def ask(question: str, sql: str | None = None) -> dict[str, dict]:
    """POST /api/ask; last payload per event type."""
    events, event = {}, None
    with httpx.stream("POST", f"{API}/api/ask", json={"question": question, "sql": sql}, timeout=120) as r:
        for line in r.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                events[event] = json.loads(line[5:])
    return events


def approx_rows(rows):
    return [tuple(pytest.approx(v, rel=1e-9, abs=0.011) if isinstance(v, float) else v for v in r) for r in rows]
