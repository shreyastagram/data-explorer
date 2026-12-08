import pytest

from app.core.config import settings
from app.storage import plan_cache
from support.agent import AgentHarness


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "sqlite_path", str(tmp_path / "c.sqlite3"))
    monkeypatch.setattr(plan_cache, "_conn", None)


@pytest.fixture
def agent():
    return AgentHarness()
