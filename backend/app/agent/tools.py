"""Tool schemas sent to the model, and turning a model reply into tool calls."""
from __future__ import annotations

import json
import re

from pydantic import ValidationError

from ..clients.llm import Usage
from ..core.config import settings
from .deps import AgentDeps
from .models import PlanJSON
from .prompts import JSON_FALLBACK

_CHART = {
    "chart_type": {"type": "string", "enum": ["line", "bar", "table"]},
    "x": {"type": "string", "description": "column alias for the x axis"},
    "y": {"type": "array", "items": {"type": "string"}, "description": "numeric column aliases"},
    "title": {"type": "string"},
}


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "required": required, "properties": properties}}}


TOOLS = [
    _tool("run_sql", "Run one read-only ClickHouse SELECT. By default its result is the answer and the task ends.", {
        "sql": {"type": "string", "description": "A single ClickHouse SELECT statement"},
        "purpose": {"type": "string", "description": "a few words on what this query checks"},
        "need_followup": {"type": "boolean", "description": "true ONLY if you must see this result before "
                                                             "writing the query that answers the question"},
        **_CHART}, ["sql"]),
    _tool("final_answer", "Finish: show the result of an earlier successful query.", {
        "query_id": {"type": "string", "description": "e.g. q2"}, **_CHART}, ["query_id"]),
    _tool("cannot_answer", "Use when the question cannot be answered from the available tables.", {
        "reason": {"type": "string"}}, ["reason"]),
    _tool("reply", "Answer in words without data: conversation, what you can do, or a short clarifying question. "
                   "Never for numbers.", {"message": {"type": "string"}}, ["message"]),
]
TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


def parse_text_tool_call(content: str) -> dict | None:
    """Some local models emit the tool call as plain JSON instead of the native tool-call field."""
    text = re.sub(r"</?tool_call>|```(?:json)?", "", content or "").strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict) or obj.get("name") not in TOOL_NAMES:
        return None
    args = obj.get("arguments") or obj.get("parameters") or {}
    return {"name": obj["name"], "arguments": args if isinstance(args, dict) else {}}


async def decide(deps: AgentDeps, messages: list[dict], usage: Usage) -> tuple[list[dict], str | None]:
    """One model decision → (tool calls, None) or ([], why the reply was unusable)."""
    res = await deps.chat(messages, usage, tools=TOOLS, max_tokens=settings.llm_max_tokens_plan)
    if res.tool_calls:
        return res.tool_calls, None
    if call := parse_text_tool_call(res.content):
        return [call], None
    retry = messages + [{"role": "assistant", "content": res.content}, {"role": "user", "content": JSON_FALLBACK}]
    res = await deps.chat(retry, usage, json_schema=PlanJSON.model_json_schema(), max_tokens=settings.llm_max_tokens_plan)
    try:
        p = PlanJSON.model_validate_json(res.content)
    except ValidationError as e:
        return [], f"reply was not a valid tool call ({e.errors()[0]['msg']})"
    return [{"name": p.action, "arguments": p.model_dump(exclude={"action"})}], None
