"""Logging: text for local development, JSON lines in production (LOG_FORMAT=json). Every record from inside an
/api/ask run carries its run_id, which is also the first SSE event, so a user report maps to log lines."""
import json
import logging
from contextvars import ContextVar

from .config import settings

run_id_var: ContextVar[str] = ContextVar("run_id", default="-")


class _RunIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = run_id_var.get()
        return True


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"), "level": record.levelname, "logger": record.name,
               "run_id": getattr(record, "run_id", "-"), "msg": record.getMessage()}
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.addFilter(_RunIdFilter())
    handler.setFormatter(_JsonFormatter() if settings.log_format == "json" else
                         logging.Formatter("%(asctime)s %(name)s %(levelname)s [%(run_id)s] %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(settings.log_level)
    if settings.log_format == "json":
        # uvicorn installs its own text handlers; send its startup, error and access lines through the JSON one too.
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            lg = logging.getLogger(name)
            lg.handlers[:] = []
            lg.propagate = True
