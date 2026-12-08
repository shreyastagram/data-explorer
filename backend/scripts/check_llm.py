"""Check that the configured LLM provider/model supports what the agent needs, before relying on it.

usage: docker compose exec backend python -m scripts.check_llm
       (or with the hosted settings: LLM_PROVIDER=openai LLM_BASE_URL=... LLM_MODEL=... LLM_API_KEY=...)

Checks, using the agent's real tool schemas: readiness, native tool calling (run_sql with a SELECT), refusal via
cannot_answer, JSON mode (the structured fallback), streaming, token usage reporting. Exit code 1 if a required
check fails. Never prints the API key.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time

from app.agent.models import PlanJSON
from app.agent.prompts import JSON_FALLBACK, SYSTEM_PROMPT
from app.agent.tools import TOOLS, parse_text_tool_call
from app.clients.llm import LLMError, Usage, provider
from app.core.config import settings


async def main() -> int:
    p = provider()
    print(f"provider={settings.llm_provider} url={settings.llm_url} model={settings.llm_model_name} "
          f"key={'set' if settings.llm_api_key else 'not set'}")
    results: list[tuple[str, bool, bool, str]] = []  # (check, required, ok, detail)

    def record(name, required, ok, detail):
        results.append((name, required, ok, detail))
        print(f"  [{'PASS' if ok else 'FAIL' if required else 'WARN'}] {name}: {detail}")

    ok, detail = await p.ready()
    record("ready", True, ok, detail)

    async def tool_call(question: str):
        """(call, how, usage, seconds): native tool call, or the JSON-in-text form the agent also accepts."""
        usage, t = Usage(), time.monotonic()
        res = await p.chat([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": question}],
                           usage, tools=TOOLS, max_tokens=settings.llm_max_tokens_plan)
        if res.tool_calls:
            return res.tool_calls[0], "native", usage, time.monotonic() - t
        return parse_text_tool_call(res.content) or {}, "text fallback", usage, time.monotonic() - t

    try:
        call, how, usage, s = await tool_call("How many trips were there on 2026-01-10?")
        sql = str(call.get("arguments", {}).get("sql", ""))
        record("tool calling", True, call.get("name") == "run_sql" and "select" in sql.lower(),
               f"{call.get('name') or 'no tool call'} via {how} {sql[:80]!r} ({s:.1f}s)")
        record("native tool-call field", False, how == "native", how)
        record("usage reported", False, usage.prompt_tokens > 0,
               f"{usage.prompt_tokens} prompt / {usage.completion_tokens} completion tokens")
        call, how, _, s = await tool_call("What will the weather be in Paris tomorrow?")
        name = call.get("name") or "no tool call"
        record("refusal via cannot_answer", False, name == "cannot_answer", f"{name} via {how} ({s:.1f}s)")
    except LLMError as e:
        record("tool calling", True, False, f"{e.code}: {e}")

    try:
        res = await p.chat([{"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": "How many trips are there?\n" + JSON_FALLBACK}],
                           Usage(), json_schema=PlanJSON.model_json_schema(), max_tokens=settings.llm_max_tokens_plan)
        PlanJSON.model_validate(json.loads(res.content))
        record("JSON mode", False, True, res.content[:80])
    except (LLMError, ValueError) as e:
        record("JSON mode", False, False, str(e)[:120])

    try:
        usage, tokens, t = Usage(), [], time.monotonic()
        async for tok in p.stream_chat([{"role": "user", "content": "Say hello in five words."}], usage, max_tokens=30):
            tokens.append(tok)
        record("streaming", True, len(tokens) > 1, f"{len(tokens)} chunks {''.join(tokens)[:60]!r} "
                                                   f"({time.monotonic() - t:.1f}s)")
    except LLMError as e:
        record("streaming", True, False, f"{e.code}: {e}")

    failed = [n for n, req, ok, _ in results if req and not ok]
    print("RESULT:", "compatible" if not failed else f"NOT compatible ({', '.join(failed)})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
