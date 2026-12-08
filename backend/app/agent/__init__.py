"""Ask pipeline: plan cache → bounded tool-calling agent loop → chart + streamed summary.

Public API: `ask(question, user_sql=None, deps=None)` yields (event, data) tuples for SSE.
"""
from .deps import AgentDeps
from .pipeline import ask

__all__ = ["AgentDeps", "ask"]
