import asyncio

from fastapi import APIRouter, HTTPException

from ..clients.clickhouse import run_readonly
from ..sql.queries import OPTIMIZED, QUERIES
from ..utils.serialization import jsonable_rows

router = APIRouter(tags=["queries"])


@router.get("/queries/{name}")
async def canonical_query(name: str, variant: str = "optimized"):
    """The 3 required queries. variant=optimized (rollup, <=30 s stale) | raw (live, deduplicated view)."""
    source = OPTIMIZED if variant == "optimized" else QUERIES
    if name not in source:
        raise HTTPException(404, f"Unknown query. Available: {list(QUERIES)}")
    cols, rows = await asyncio.to_thread(run_readonly, source[name])
    return {"sql": source[name].strip(), "columns": cols, "rows": jsonable_rows(rows)}
