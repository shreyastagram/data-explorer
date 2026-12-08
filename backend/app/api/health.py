"""Liveness (`/health`: the process answers) and readiness (`/ready`: dependencies usable)."""
import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..clients import llm
from ..clients.clickhouse import admin_client, readonly_client
from ..core.config import settings

router = APIRouter(tags=["health"])


async def _ping(client_factory) -> tuple[bool, str]:
    try:
        await asyncio.wait_for(asyncio.to_thread(lambda: client_factory().command("SELECT 1")), timeout=5)
        return True, "ok"
    except Exception as e:  # noqa: BLE001 - report, don't raise
        return False, e.__class__.__name__


@router.get("/health")
async def health():
    """Liveness for container orchestrators: no dependency checks, so a slow DB never restarts the API."""
    return {"status": "ok"}


@router.get("/ready")
async def ready():
    """Readiness: ClickHouse (admin + read-only user) and the configured LLM. 503 until all are usable."""
    (ch_ok, ch_detail), (ro_ok, ro_detail), (llm_ok, llm_detail) = await asyncio.gather(
        _ping(admin_client), _ping(readonly_client), llm.ready())
    body = {
        "ready": ch_ok and ro_ok and llm_ok,
        "clickhouse": {"ok": ch_ok and ro_ok, "detail": ch_detail if not ch_ok else ro_detail},
        "llm": {"ok": llm_ok, "provider": settings.llm_provider, "model": settings.llm_model_name,
                "detail": llm_detail},
    }
    return JSONResponse(body, status_code=200 if body["ready"] else 503)
