"""OpenAI-compatible Chat Completions (/chat/completions): hosted APIs (e.g. Groq, Gemini's OpenAI endpoint,
OpenRouter, Mistral) and local servers that speak the same protocol. Needs a model with tool calling."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from .base import ChatResult, LLMError
from .http import error_for, post_json


def to_openai_messages(messages: list[dict]) -> list[dict]:
    """Neutral messages → OpenAI wire format: tool calls get ids, tool results reference them, args are JSON text."""
    out, pending, n = [], [], 0
    for m in messages:
        if m["role"] == "assistant" and m.get("tool_calls"):
            calls = []
            for c in m["tool_calls"]:
                n += 1
                cid = f"call_{n}"
                pending.append(cid)
                fn = c["function"]
                calls.append({"id": cid, "type": "function", "function": {
                    "name": fn["name"] or "unknown", "arguments": json.dumps(fn.get("arguments") or {})}})
            out.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": calls})
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": pending.pop(0) if pending else f"call_{n}",
                        "content": m["content"]})
        else:
            out.append({"role": m["role"], "content": m.get("content") or ""})
    return out


def _tool_calls(msg: dict) -> list[dict]:
    calls = []
    for c in msg.get("tool_calls") or []:
        fn = c.get("function", {})
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        calls.append({"name": fn.get("name"), "arguments": args if isinstance(args, dict) else {}})
    return calls


class OpenAICompatProvider:
    name = "openai"

    def __init__(self, base_url: str, model: str, api_key: str | None, timeout_s: float, max_retries: int = 2,
                 retry_max_wait_s: float = 20, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url, self.model, self.api_key = base_url.rstrip("/"), model, api_key
        self.timeout_s, self.max_retries, self.retry_max_wait_s = timeout_s, max_retries, retry_max_wait_s
        self.transport = transport

    @property
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout or self.timeout_s, transport=self.transport)

    def _body(self, messages: list[dict], max_tokens: int, **extra) -> dict:
        return {"model": self.model, "messages": to_openai_messages(messages), "temperature": 0,
                "max_tokens": max_tokens, **extra}

    async def chat(self, messages, usage, tools=None, json_schema=None, max_tokens=512) -> ChatResult:
        body = self._body(messages, max_tokens)
        if tools:
            body["tools"], body["tool_choice"] = tools, "auto"
        if json_schema:  # JSON mode is the widely supported subset; the prompt lists the fields
            body["response_format"] = {"type": "json_object"}
        async with self._client() as client:
            data = await post_json(client, f"{self.base_url}/chat/completions", body, "LLM provider",
                                   self.max_retries, self.retry_max_wait_s, self._headers)
        u = data.get("usage") or {}
        usage.add(u.get("prompt_tokens"), u.get("completion_tokens"))
        try:
            msg = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"LLM provider returned no choices: {str(data)[:200]}", "llm_unavailable") from e
        return ChatResult(content=msg.get("content") or "", tool_calls=_tool_calls(msg))

    async def stream_chat(self, messages, usage, max_tokens=400) -> AsyncIterator[str]:
        body = self._body(messages, max_tokens, stream=True, stream_options={"include_usage": True})
        counted = False
        try:
            async with self._client() as client, client.stream(
                    "POST", f"{self.base_url}/chat/completions", json=body, headers=self._headers) as r:
                if r.status_code != 200:
                    raise error_for(r.status_code, (await r.aread()).decode(errors="replace"), "LLM provider")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    for choice in chunk.get("choices") or []:
                        if token := (choice.get("delta") or {}).get("content"):
                            yield token
                    if u := chunk.get("usage"):
                        usage.add(u.get("prompt_tokens"), u.get("completion_tokens"))
                        counted = True
        except httpx.TimeoutException as e:
            raise LLMError(f"LLM provider timed out ({e.__class__.__name__}).", "llm_timeout") from e
        except httpx.HTTPError as e:
            raise LLMError(f"LLM provider unreachable: {e.__class__.__name__}", "llm_unavailable") from e
        if not counted:  # provider doesn't report streaming usage: still count the call
            usage.add(0, 0)

    async def ready(self) -> tuple[bool, str]:
        if not self.api_key and "localhost" not in self.base_url and "ollama" not in self.base_url:
            return False, "LLM_API_KEY is not set"
        try:
            async with self._client(10) as client:
                r = await client.get(f"{self.base_url}/models", headers=self._headers)
        except httpx.HTTPError as e:
            return False, f"provider unreachable ({e.__class__.__name__})"
        if r.status_code in (401, 403):
            return False, "API key rejected"
        if r.status_code != 200:
            return False, f"provider returned {r.status_code}"
        try:
            ids = {m.get("id", "").removeprefix("models/") for m in r.json().get("data", [])}
        except ValueError:
            return True, "reachable"
        return (True, "model available") if not ids or self.model in ids else (False, f"model {self.model} not listed")
