"""LLM clients. Gemini (default), Groq or NVIDIA NIM, called over plain HTTPS with httpx.

All are asked for a JSON reply at temperature 0. Rate limits (429), server
errors (5xx) and timeouts are retried with exponential backoff; anything else
becomes an LLMError, which the API turns into a clear 503 message.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import NIM_HOSTED_URL, Settings

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}
THINK = re.compile(r"<think>.*?</think>", re.S)  # reasoning models may write their thinking inline


class LLMError(RuntimeError):
    """The language model could not give an answer (no key, quota, outage, bad reply)."""


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0


class LLMClient(Protocol):
    name: str

    def complete_json(self, system: str, user: str) -> LLMResponse: ...


def _post_with_retries(url: str, *, json: dict, headers: dict, timeout: float, retries: int) -> dict:
    delay = 1.0
    deadline = time.monotonic() + 2 * timeout  # never hold a request longer than this in total
    for attempt in range(retries + 1):
        try:
            r = httpx.post(url, json=json, headers=headers, timeout=timeout)
        except httpx.TimeoutException as exc:
            if attempt == retries:
                raise LLMError(f"the LLM did not answer within {timeout:.0f}s") from exc
            log.warning("LLM timeout, retrying (%d/%d)", attempt + 1, retries)
        except httpx.HTTPError as exc:
            raise LLMError(f"cannot reach the LLM API: {exc.__class__.__name__}") from exc
        else:
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError as exc:
                    raise LLMError("the LLM API returned a reply that is not JSON") from exc
            message = _error_message(r)
            if r.status_code not in RETRY_STATUS or attempt == retries:
                raise LLMError(f"LLM API error {r.status_code}: {message}")
            retry_after = r.headers.get("retry-after", "")
            delay = float(retry_after) if retry_after.replace(".", "", 1).isdigit() else delay
            log.warning("LLM API %s (%s), retrying in %.1fs", r.status_code, message[:80], delay)
        if time.monotonic() + min(delay, 20) > deadline:
            raise LLMError("the LLM API is still failing after retries; try again in a minute")
        time.sleep(min(delay, 20))
        delay *= 2
    raise LLMError("LLM request failed")  # not reached


def _error_message(r: httpx.Response) -> str:
    try:
        body = r.json()
        err = body.get("error", body)
        if isinstance(err, dict):  # OpenAI/Gemini put it in "message", NVIDIA in "detail"
            err = err.get("message") or err.get("detail") or err
        return str(err)[:300]
    except (ValueError, AttributeError):
        return r.text[:300]


class GeminiClient:
    def __init__(self, api_key: str, model: str, timeout: float = 60, retries: int = 3):
        self.api_key, self.model, self.timeout, self.retries = api_key, model, timeout, retries
        self.name = f"gemini/{model}"

    def complete_json(self, system: str, user: str) -> LLMResponse:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
        }
        t0 = time.perf_counter()
        data = _post_with_retries(
            url, json=body, headers={"x-goog-api-key": self.api_key}, timeout=self.timeout, retries=self.retries
        )
        candidates = data.get("candidates") or []
        if not candidates:
            reason = data.get("promptFeedback", {}).get("blockReason", "no candidates")
            raise LLMError(f"Gemini returned no answer ({reason})")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text.strip():
            raise LLMError(f"Gemini returned an empty answer ({candidates[0].get('finishReason')})")
        usage = data.get("usageMetadata", {})
        return LLMResponse(
            text=text,
            model=self.model,
            input_tokens=usage.get("promptTokenCount", 0),
            output_tokens=usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
            latency_ms=(time.perf_counter() - t0) * 1000,
        )


def _openai_chat(
    url: str, api_key: str, body: dict, *, provider: str, model: str, timeout: float, retries: int
) -> LLMResponse:
    """POST to an OpenAI-compatible /chat/completions endpoint and read the answer text."""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    t0 = time.perf_counter()
    data = _post_with_retries(url, json=body, headers=headers, timeout=timeout, retries=retries)
    try:
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""  # reasoning, if any, is in reasoning_content
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise LLMError(f"{provider} returned an unexpected reply") from exc
    text = THINK.sub("", text).strip()
    if not text and choice.get("finish_reason") == "length":
        raise LLMError(f"{provider} used up its token limit before writing the answer")
    usage = data.get("usage") or {}
    return LLMResponse(
        text=text,
        model=model,
        input_tokens=usage.get("prompt_tokens", 0),
        output_tokens=usage.get("completion_tokens", 0),
        latency_ms=(time.perf_counter() - t0) * 1000,
    )


class GroqClient:
    """Groq's OpenAI-compatible chat completions endpoint."""

    def __init__(self, api_key: str, model: str, timeout: float = 60, retries: int = 3):
        self.api_key, self.model, self.timeout, self.retries = api_key, model, timeout, retries
        self.name = f"groq/{model}"

    def complete_json(self, system: str, user: str) -> LLMResponse:
        body = {
            "model": self.model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        return _openai_chat(
            "https://api.groq.com/openai/v1/chat/completions",
            self.api_key,
            body,
            provider="Groq",
            model=self.model,
            timeout=self.timeout,
            retries=self.retries,
        )


class NIMClient:
    """NVIDIA NIM: the hosted API catalog (build.nvidia.com) or a self-hosted NIM container.
    Both speak the OpenAI chat completions format.

    * No JSON mode is requested: the hosted models do not document `response_format`.
      The prompt asks for JSON only and the pipeline extracts it from the reply.
    * Thinking is switched off (`enable_thinking: false`, honoured by the Nemotron models),
      so the reply is the answer only and comes back fast. Models that reason anyway return
      it in `reasoning_content` or in <think> tags, and both are ignored.
    """

    MAX_TOKENS = 4096  # a JSON answer needs well under 1,000; the rest is room for a model that reasons

    def __init__(
        self, api_key: str, model: str, base_url: str = NIM_HOSTED_URL, timeout: float = 60, retries: int = 3
    ):
        self.api_key, self.model, self.timeout, self.retries = api_key, model, timeout, retries
        self.url = f"{base_url.rstrip('/')}/chat/completions"
        self.name = f"nim/{model}"

    def complete_json(self, system: str, user: str) -> LLMResponse:
        body = {
            "model": self.model,
            "temperature": 0.0,
            "max_tokens": self.MAX_TOKENS,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "chat_template_kwargs": {"enable_thinking": False},
        }
        return _openai_chat(
            self.url,
            self.api_key,
            body,
            provider="NVIDIA NIM",
            model=self.model,
            timeout=self.timeout,
            retries=self.retries,
        )


def make_llm(settings: Settings) -> LLMClient:
    provider = settings.llm_provider
    if provider == "gemini":
        if not settings.gemini_api_key:
            raise LLMError("GEMINI_API_KEY is not set (copy .env.example to .env and add a key)")
        return GeminiClient(
            settings.gemini_api_key, settings.gemini_model, settings.llm_timeout_s, settings.llm_max_retries
        )
    if provider == "groq":
        if not settings.groq_api_key:
            raise LLMError("GROQ_API_KEY is not set (copy .env.example to .env and add a key)")
        return GroqClient(settings.groq_api_key, settings.groq_model, settings.llm_timeout_s, settings.llm_max_retries)
    if provider in ("nim", "nvidia"):
        # a self-hosted NIM (NIM_BASE_URL changed) may run without a key; the hosted catalog needs one
        if not settings.nvidia_api_key and settings.nim_base_url.rstrip("/") == NIM_HOSTED_URL:
            raise LLMError("NVIDIA_API_KEY is not set (get a key at build.nvidia.com and add it to .env)")
        return NIMClient(
            settings.nvidia_api_key,
            settings.nim_model,
            settings.nim_base_url,
            settings.llm_timeout_s,
            settings.llm_max_retries,
        )
    raise LLMError(f"unknown LLM_PROVIDER '{provider}' (use gemini, groq or nim)")
