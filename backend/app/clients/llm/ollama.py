"""Ollama native API (/api/chat): local models, no key."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from .base import ChatResult, LLMError
from .http import error_for, post_json


def _tool_calls(msg: dict) -> list[dict]:
    calls = []
    for c in msg.get("tool_calls") or []:
        fn = c.get("function", {})
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        calls.append({"name": fn.get("name"), "arguments": args or {}})
    return calls


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout_s: float, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url, self.model, self.timeout_s, self.transport = base_url.rstrip("/"), model, timeout_s, transport

    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout or self.timeout_s, transport=self.transport)

    def _payload(self, messages: list[dict], max_tokens: int, **extra) -> dict:
        # num_predict caps output tokens: bounds latency and stops a model that rambles instead of calling a tool
        return {"model": self.model, "messages": messages, "think": False,
                "options": {"temperature": 0, "num_ctx": 8192, "num_predict": max_tokens}, **extra}

    async def chat(self, messages, usage, tools=None, json_schema=None, max_tokens=512) -> ChatResult:
        body = self._payload(messages, max_tokens, stream=False)
        if tools:
            body["tools"] = tools
        if json_schema:
            body["format"] = json_schema  # Ollama enforces the schema
        async with self._client() as client:
            data = await post_json(client, f"{self.base_url}/api/chat", body, "Ollama", max_retries=0, max_wait_s=0)
        usage.add(data.get("prompt_eval_count"), data.get("eval_count"))
        msg = data.get("message", {})
        return ChatResult(content=msg.get("content") or "", tool_calls=_tool_calls(msg))

    async def stream_chat(self, messages, usage, max_tokens=400) -> AsyncIterator[str]:
        try:
            async with self._client() as client, client.stream(
                    "POST", f"{self.base_url}/api/chat", json=self._payload(messages, max_tokens, stream=True)) as r:
                if r.status_code != 200:
                    raise error_for(r.status_code, (await r.aread()).decode(errors="replace"), "Ollama")
                async for line in r.aiter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if token := chunk.get("message", {}).get("content"):
                        yield token
                    if chunk.get("done"):
                        usage.add(chunk.get("prompt_eval_count"), chunk.get("eval_count"))
        except httpx.TimeoutException as e:
            raise LLMError(f"Ollama timed out ({e.__class__.__name__}).", "llm_timeout") from e
        except httpx.HTTPError as e:
            raise LLMError(f"Ollama unreachable: {e.__class__.__name__}", "llm_unavailable") from e

    async def ready(self) -> tuple[bool, str]:
        try:
            async with self._client(5) as client:
                r = await client.get(f"{self.base_url}/api/tags")
            names = {m["name"] for m in r.json().get("models", [])}
        except (httpx.HTTPError, ValueError, KeyError) as e:
            return False, f"Ollama unreachable at {self.base_url} ({e.__class__.__name__})"
        if self.model in names or f"{self.model}:latest" in names:
            return True, "model loaded"
        return False, f"model {self.model} not pulled yet"
