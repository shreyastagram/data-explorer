"""HTTP layer: one router per resource, all under /api."""
from fastapi import APIRouter

from . import about, ask, health, queries, stats

router = APIRouter(prefix="/api")
for module in (health, about, stats, queries, ask):
    router.include_router(module.router)
