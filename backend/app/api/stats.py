import logging

from clickhouse_connect.driver.exceptions import ClickHouseError
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..services.stats import live_stats
from ..storage import plan_cache

router = APIRouter(tags=["stats"])
log = logging.getLogger("api")


@router.get("/stats")
async def stats():
    """503 while ClickHouse is unreachable (the UI keeps the last values and shows a notice)."""
    try:
        return await live_stats()
    except (ClickHouseError, OSError) as e:
        log.warning("stats unavailable: %s", type(e).__name__)
        return JSONResponse({"code": "db_unavailable", "message": "The database is not reachable.",
                             "retryable": True}, status_code=503)


@router.get("/token-stats")
async def token_stats():
    return plan_cache.token_stats()
