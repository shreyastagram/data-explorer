"""GET /api/about: what the assistant can explore, for the UI's welcome card (single source: the catalog)."""
from fastapi import APIRouter

from ..agent.conversation import EXAMPLES, LIMITS
from ..core.config import settings
from ..sql.catalog import CATALOG

router = APIRouter(tags=["about"])


@router.get("/about")
async def about():
    return {
        "name": "Data Explorer",
        "dataset": "NYC yellow-taxi trips, January 2026, with new trips streaming in live",
        "tables": [{"name": n, "description": t["description"], "columns": list(t["columns"])} for n, t in
                   CATALOG.items()],
        "capabilities": ["Plain-English questions → read-only SQL → chart or table + short explanation",
                         "Multi-step questions (find a value, then drill into it)", "Follow-up questions",
                         "See and edit the SQL behind every answer"],
        "limits": LIMITS,
        "examples": EXAMPLES,
        "model": {"provider": settings.llm_provider, "name": settings.llm_model_name},
    }
