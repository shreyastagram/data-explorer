"""Exponential backoff with jitter for transient DB/network errors."""
from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable

from ..config import CONFIG

log = logging.getLogger("retry")


def with_retry[T](fn: Callable[[], T], attempts: int | None = None, base: float | None = None) -> T:
    attempts = attempts or CONFIG.worker.insert_attempts
    base = CONFIG.worker.backoff_base_s if base is None else base
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - any DB/network error is retryable here
            if attempt == attempts:
                raise
            delay = base * 2 ** (attempt - 1) * (0.5 + random.random())
            log.warning("attempt %d/%d failed (%s); retrying in %.2fs", attempt, attempts, e, delay)
            time.sleep(delay)
    raise AssertionError("unreachable")
