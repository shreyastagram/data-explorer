"""POST /api/ask: one message in, a Server-Sent Events stream out (contract: agent/events.py)."""
import json
import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from ..agent import ask
from ..agent.conversation import PriorTurn
from ..core.config import settings

router = APIRouter(tags=["ask"])
log = logging.getLogger("api")


class StreamLimiter:
    """Caps concurrent /api/ask streams in this process (protects the LLM quota and the event loop)."""

    def __init__(self, limit: int):
        self.limit, self.active = limit, 0

    @property
    def full(self) -> bool:
        return self.active >= self.limit

    def acquire(self) -> None:
        self.active += 1

    def release(self) -> None:
        self.active = max(0, self.active - 1)


limiter = StreamLimiter(settings.max_concurrent_asks)


class HistoryTurn(BaseModel):
    question: str = Field(max_length=500)
    sql: str | None = Field(default=None, max_length=5000)
    answer: str | None = Field(default=None, max_length=2000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    sql: str | None = Field(default=None, max_length=5000)  # user-edited SQL, still guardrailed
    history: list[HistoryTurn] = Field(default=[], max_length=20)  # earlier turns, oldest first


@router.post("/ask")
async def ask_endpoint(req: AskRequest):
    """Streams run, activity, step, result, token, cannot_answer, error and done events. Each SSE message has an
    increasing `id` so clients can drop duplicates. 429 when the server is at MAX_CONCURRENT_ASKS."""
    if limiter.full:
        return JSONResponse({"code": "busy", "message": "The assistant is busy with other questions. Try again in "
                                                        "a few seconds.", "retryable": True}, status_code=429)
    history = [PriorTurn(t.question, t.sql, t.answer) for t in req.history]

    async def events():
        # Taken inside the stream so a client that disconnects before it starts never holds a slot.
        limiter.acquire()
        try:
            seq = 0
            async for event, data in ask(req.question.strip(), req.sql, history=history):
                seq += 1
                yield {"id": str(seq), "event": event, "data": json.dumps(data)}
        finally:
            limiter.release()

    # X-Accel-Buffering: tell nginx-style proxies not to buffer; pings keep idle connections open during
    # long model calls; send_timeout drops clients that stop reading.
    return EventSourceResponse(events(), ping=settings.sse_ping_s, send_timeout=30,
                               headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"})
