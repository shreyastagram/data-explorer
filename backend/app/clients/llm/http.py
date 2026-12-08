"""HTTP helpers shared by providers: status → LLMError mapping and bounded retries."""
from __future__ import annotations

import asyncio
import logging
import random

import httpx

from .base import LLMError

log = logging.getLogger("llm")
RETRYABLE = {429, 500, 502, 503, 504}


def error_for(status: int, body: str, provider: str) -> LLMError:
    detail = body[:300].replace("\n", " ")
    if status in (401, 403):
        return LLMError(f"{provider} rejected the API key ({status}). Check LLM_API_KEY.", "llm_auth")
    if status == 429:
        return LLMError(f"{provider} rate limit or quota exceeded. Try again shortly.", "llm_rate_limited")
    if status == 404 and "model" in detail.lower() and "not found" in detail.lower():
        # Ollama answers 404 while the model is still being pulled on first start: a wait, not a bad request.
        return LLMError(f"The model is not available on {provider} yet: it is still downloading on first start, "
                        "or LLM_MODEL/OLLAMA_MODEL names a model that does not exist. Check /api/ready.",
                        "llm_unavailable")
    if status in (400, 404, 422):
        return LLMError(f"{provider} rejected the request ({status}): {detail}", "llm_bad_request")
    return LLMError(f"{provider} error {status}: {detail}", "llm_unavailable")


def retry_after_s(resp: httpx.Response, attempt: int) -> float:
    try:
        return float(resp.headers.get("retry-after", ""))
    except ValueError:
        return min(2 ** attempt, 8) + random.random()


async def post_json(client: httpx.AsyncClient, url: str, body: dict, provider: str, max_retries: int,
                    max_wait_s: float, headers: dict | None = None) -> dict:
    """POST with retries on 429/5xx (honouring Retry-After) while the total wait stays under `max_wait_s`."""
    waited = 0.0
    for attempt in range(max_retries + 1):
        try:
            r = await client.post(url, json=body, headers=headers)
        except httpx.TimeoutException as e:
            raise LLMError(f"{provider} timed out ({e.__class__.__name__}).", "llm_timeout") from e
        except httpx.HTTPError as e:
            raise LLMError(f"{provider} unreachable: {e.__class__.__name__}", "llm_unavailable") from e
        if r.status_code == 200:
            return r.json()
        wait = retry_after_s(r, attempt)
        if r.status_code not in RETRYABLE or attempt == max_retries or waited + wait > max_wait_s:
            raise error_for(r.status_code, r.text, provider)
        log.warning("%s returned %d, retrying in %.1fs", provider, r.status_code, wait)
        waited += wait
        await asyncio.sleep(wait)
    raise AssertionError("unreachable")
