"""The queue message contract between producer and worker: {"batch_id", "produced_at", "rows": [...]}.

Both sides depend on this module, never on each other.
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime


class PoisonMessage(Exception):
    """The body can't be decoded: retrying won't help, so SQS redrive moves it to the DLQ."""


def encode_batch(rows: list[dict]) -> str:
    return json.dumps({"batch_id": str(uuid.uuid4()), "produced_at": datetime.now(UTC).isoformat(), "rows": rows})


def decode_batch(body: str) -> list:
    """Rows of a message (each still untrusted). Raises PoisonMessage."""
    try:
        rows = json.loads(body)["rows"]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise PoisonMessage(str(e)) from e
    if not isinstance(rows, list):
        raise PoisonMessage("rows is not a list")
    return rows
