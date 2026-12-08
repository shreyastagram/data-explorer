"""LLM providers against fake HTTP servers (httpx.MockTransport, injected): wire format, errors, retries, streaming."""
import asyncio
import json

import httpx
import pytest

from app.agent.events import RETRYABLE as RETRYABLE_CODES
from app.clients.llm import LLMError, Usage, build_provider
from app.clients.llm.ollama import OllamaProvider
from app.clients.llm.openai_compat import OpenAICompatProvider, to_openai_messages
from app.core.config import Settings

HISTORY = [
    {"role": "system", "content": "sys"},
    {"role": "user", "content": "q"},
    {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "run_sql", "arguments": {"sql": "S"}}}]},
    {"role": "tool", "content": "q1: 1 row", "tool_name": "run_sql"},
]


def run(coro):
    return asyncio.run(coro)


def openai(handler, **kw) -> OpenAICompatProvider:
    return OpenAICompatProvider("https://llm.test/v1", "m", "secret", 5, retry_max_wait_s=1,
                                transport=httpx.MockTransport(handler), **kw)


def completion(message: dict, usage=(10, 3)) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": message}],
                                     "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}})


def test_neutral_history_becomes_openai_wire_format():
    out = to_openai_messages(HISTORY)
    call = out[2]["tool_calls"][0]
    assert call["id"] == "call_1" and call["type"] == "function" and json.loads(call["function"]["arguments"]) == {
        "sql": "S"}
    assert out[3] == {"role": "tool", "tool_call_id": "call_1", "content": "q1: 1 row"}


def test_openai_tool_call_usage_and_auth_header():
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"], seen["body"] = req.headers["authorization"], json.loads(req.content)
        return completion({"content": None, "tool_calls": [
            {"id": "x", "type": "function", "function": {"name": "run_sql", "arguments": '{"sql": "SELECT 1"}'}}]})

    usage = Usage()
    res = run(openai(handler).chat(HISTORY, usage, tools=[{"type": "function"}]))
    assert res.tool_calls == [{"name": "run_sql", "arguments": {"sql": "SELECT 1"}}]
    assert seen["auth"] == "Bearer secret" and seen["body"]["tool_choice"] == "auto"
    assert (usage.prompt_tokens, usage.completion_tokens, usage.calls) == (10, 3, 1)


def test_openai_json_mode_requested_for_structured_fallback():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return completion({"content": '{"action": "cannot_answer"}'})

    run(openai(handler).chat(HISTORY, Usage(), json_schema={"type": "object"}))
    assert seen["body"]["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("status,code", [(401, "llm_auth"), (403, "llm_auth"), (400, "llm_bad_request"),
                                         (429, "llm_rate_limited"), (503, "llm_unavailable")])
def test_openai_errors_map_to_user_facing_codes(status, code):
    with pytest.raises(LLMError) as e:
        run(openai(lambda req: httpx.Response(status, headers={"retry-after": "0"}, text="nope"),
                   max_retries=1).chat(HISTORY, Usage()))
    assert e.value.code == code and "secret" not in str(e.value)


def test_openai_retries_rate_limit_then_succeeds():
    attempts = []

    def handler(req):
        attempts.append(1)
        if len(attempts) < 3:
            return httpx.Response(429, headers={"retry-after": "0"})
        return completion({"content": "ok"})

    assert run(openai(handler).chat(HISTORY, Usage())).content == "ok" and len(attempts) == 3


def test_openai_gives_up_when_retry_after_exceeds_budget():
    attempts = []

    def handler(req):
        attempts.append(1)
        return httpx.Response(429, headers={"retry-after": "30"})

    with pytest.raises(LLMError) as e:
        run(openai(handler).chat(HISTORY, Usage()))
    assert e.value.code == "llm_rate_limited" and len(attempts) == 1  # doesn't sleep 30 s on a 1 s budget


def test_openai_timeout():
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)

    with pytest.raises(LLMError) as e:
        run(openai(handler).chat(HISTORY, Usage()))
    assert e.value.code == "llm_timeout"


def sse(*chunks) -> httpx.Response:
    body = "".join(f"data: {json.dumps(c) if isinstance(c, dict) else c}\n\n" for c in chunks)
    return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})


async def collect(gen):
    return [t async for t in gen]


def test_openai_stream_tokens_and_usage():
    def handler(req):
        assert json.loads(req.content)["stream"] is True
        return sse({"choices": [{"delta": {"content": "Hel"}}]}, {"choices": [{"delta": {"content": "lo"}}]},
                   {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 2}}, "[DONE]")

    usage = Usage()
    assert run(collect(openai(handler).stream_chat(HISTORY, usage))) == ["Hel", "lo"]
    assert (usage.prompt_tokens, usage.calls) == (7, 1)


def test_openai_stream_without_usage_still_counts_the_call():
    usage = Usage()
    run(collect(openai(lambda r: sse({"choices": [{"delta": {"content": "x"}}]}, "[DONE]")).stream_chat(HISTORY, usage)))
    assert usage.calls == 1


def test_openai_stream_error_status():
    with pytest.raises(LLMError) as e:
        run(collect(openai(lambda r: httpx.Response(401, text="bad key")).stream_chat(HISTORY, Usage())))
    assert e.value.code == "llm_auth"


def test_openai_ready_requires_key_for_hosted_urls():
    p = OpenAICompatProvider("https://llm.test/v1", "m", None, 5)
    assert run(p.ready()) == (False, "LLM_API_KEY is not set")


def test_openai_ready_checks_model_listing():
    p = openai(lambda r: httpx.Response(200, json={"data": [{"id": "other"}]}))
    assert run(p.ready()) == (False, "model m not listed")


def ollama(handler) -> OllamaProvider:
    return OllamaProvider("http://ollama.test", "m", 5, transport=httpx.MockTransport(handler))


def test_ollama_tool_call_and_schema_format():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"message": {"content": "", "tool_calls": [
            {"function": {"name": "run_sql", "arguments": {"sql": "S"}}}]}, "prompt_eval_count": 5, "eval_count": 2})

    usage = Usage()
    res = run(ollama(handler).chat(HISTORY, usage, json_schema={"type": "object"}))
    assert res.tool_calls == [{"name": "run_sql", "arguments": {"sql": "S"}}]
    assert seen["body"]["format"] == {"type": "object"} and seen["body"]["options"]["num_predict"] == 512
    assert usage.prompt_tokens == 5


def test_ollama_stream():
    lines = "\n".join(json.dumps(c) for c in [{"message": {"content": "a"}}, {"message": {"content": "b"}, "done": True,
                                                                              "prompt_eval_count": 4, "eval_count": 2}])
    usage = Usage()
    assert run(collect(ollama(lambda r: httpx.Response(200, text=lines)).stream_chat(HISTORY, usage))) == ["a", "b"]
    assert usage.prompt_tokens == 4


def test_provider_selection_from_settings():
    hosted = build_provider(Settings(llm_provider="openai", llm_base_url="https://api.example/v1", llm_model="x",
                                     llm_api_key="k"))
    assert isinstance(hosted, OpenAICompatProvider) and (hosted.model, hosted.api_key) == ("x", "k")
    local = build_provider(Settings(llm_provider="ollama", ollama_model="qwen"))
    assert isinstance(local, OllamaProvider) and local.model == "qwen"


def test_api_key_is_not_in_settings_repr():
    assert "topsecret" not in repr(Settings(llm_api_key="topsecret"))


def test_startup_problems_flag_dev_defaults_and_missing_llm_config():
    from app.core.config import Settings
    dev = Settings(_env_file=None, llm_provider="ollama")
    assert dev.startup_problems() == ["CLICKHOUSE_PASSWORD is still the development default",
                                      "EXPLORER_PASSWORD is still the development default"]
    hosted = Settings(_env_file=None, clickhouse_password="x1", explorer_password="x2", llm_provider="openai",
                      llm_base_url="https://llm.example.test/v1", llm_model="m")
    assert hosted.startup_problems() == ["LLM_PROVIDER=openai needs LLM_API_KEY for a hosted endpoint"]
    ok = Settings(_env_file=None, clickhouse_password="x1", explorer_password="x2", llm_provider="openai",
                  llm_base_url="https://llm.example.test/v1", llm_model="m", llm_api_key="test-key")
    assert ok.startup_problems() == [] and "test-key" not in repr(ok)


def test_model_not_pulled_yet_is_unavailable_and_retryable_not_a_bad_request():
    """First start: Ollama answers 404 until the model download finishes; the user should be told to retry."""
    body = '{"error":"model \'qwen2.5-coder:7b\' not found"}'
    with pytest.raises(LLMError) as e:
        run(ollama(lambda req: httpx.Response(404, text=body)).chat(HISTORY, Usage()))
    assert e.value.code == "llm_unavailable" and e.value.code in RETRYABLE_CODES
    assert "still downloading" in str(e.value)
    with pytest.raises(LLMError) as other:
        run(openai(lambda req: httpx.Response(404, text="no such route"), max_retries=1).chat(HISTORY, Usage()))
    assert other.value.code == "llm_bad_request"
