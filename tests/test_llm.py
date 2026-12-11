"""LLM clients: the request each provider gets and how its reply is read. HTTP is faked."""

from __future__ import annotations

from dataclasses import replace

import httpx
import pytest

from app import llm
from app.config import NIM_HOSTED_URL, settings
from app.llm import GroqClient, LLMError, NIMClient, make_llm


@pytest.fixture
def fake_post(monkeypatch):
    """Replace httpx.post: record each request and answer with the queued replies."""
    calls: list[dict] = []
    replies: list[httpx.Response] = []

    def post(url, json, headers, timeout):
        calls.append({"url": url, "json": json, "headers": headers})
        return replies.pop(0)

    monkeypatch.setattr(llm.httpx, "post", post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    return calls, replies


def chat_reply(content, finish_reason="stop", **message) -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"message": {"role": "assistant", "content": content, **message}, "finish_reason": finish_reason}],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 80},
    })


def nim_settings(**changes):
    values = {"llm_provider": "nim", "nvidia_api_key": "test-key", "nim_base_url": NIM_HOSTED_URL, **changes}
    return replace(settings, **values)


def test_make_llm_builds_the_nim_client():
    client = make_llm(nim_settings(nim_model="nvidia/some-model"))
    assert isinstance(client, NIMClient)
    assert client.name == "nim/nvidia/some-model"
    assert client.url == "https://integrate.api.nvidia.com/v1/chat/completions"


def test_nim_without_a_key_is_a_clear_error():
    with pytest.raises(LLMError, match="NVIDIA_API_KEY"):
        make_llm(nim_settings(nvidia_api_key=""))


def test_self_hosted_nim_needs_no_key():
    client = make_llm(nim_settings(nvidia_api_key="", nim_base_url="http://localhost:8000/v1/"))
    assert client.url == "http://localhost:8000/v1/chat/completions"


def test_nim_request_and_reply(fake_post):
    calls, replies = fake_post
    replies.append(chat_reply('{"answer": "ok"}', reasoning_content="thinking that must be ignored"))
    r = NIMClient("test-key", "nvidia/m").complete_json("system rules", "the question")

    assert r.text == '{"answer": "ok"}'
    assert (r.input_tokens, r.output_tokens, r.model) == (1200, 80, "nvidia/m")
    sent = calls[0]
    assert sent["url"].endswith("/v1/chat/completions")
    assert sent["headers"] == {"Authorization": "Bearer test-key"}
    assert sent["json"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert "response_format" not in sent["json"]  # not documented for the hosted NIM models
    assert [m["role"] for m in sent["json"]["messages"]] == ["system", "user"]


def test_inline_thinking_is_removed(fake_post):
    _, replies = fake_post
    replies.append(chat_reply('<think>Debt ratio 0.5 > 0.45 {so reject}</think>\n{"answer": "No."}'))
    assert NIMClient("k", "m").complete_json("s", "u").text == '{"answer": "No."}'


def test_running_out_of_tokens_while_reasoning_is_reported(fake_post):
    _, replies = fake_post
    replies.append(chat_reply(None, finish_reason="length"))
    with pytest.raises(LLMError, match="token limit"):
        NIMClient("k", "m").complete_json("s", "u")


def test_rate_limit_is_retried(fake_post):
    calls, replies = fake_post
    replies += [httpx.Response(429, json={"error": {"message": "Too Many Requests"}}), chat_reply('{"answer": "ok"}')]
    assert NIMClient("k", "m", retries=2).complete_json("s", "u").text == '{"answer": "ok"}'
    assert len(calls) == 2


def test_nvidia_error_detail_is_readable(fake_post):
    _, replies = fake_post
    replies.append(httpx.Response(403, json={"status": 403, "title": "Forbidden", "detail": "Authorization failed"}))
    with pytest.raises(LLMError, match="LLM API error 403: Authorization failed$"):
        NIMClient("bad-key", "m").complete_json("s", "u")


def test_groq_still_asks_for_json_mode(fake_post):
    calls, replies = fake_post
    replies.append(chat_reply('{"answer": "ok"}'))
    assert GroqClient("k", "llama").complete_json("s", "u").text == '{"answer": "ok"}'
    assert calls[0]["json"]["response_format"] == {"type": "json_object"}
