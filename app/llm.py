"""LLM clients. Gemini (default), Groq or NVIDIA NIM, called over plain HTTPS with httpx.

All are asked for a JSON reply at temperature 0. Rate limits (429), server
errors (5xx) and timeouts are retried with exponential backoff; anything else
becomes an LLMError, which the API turns into a clear 503 message.

Images: complete_json() can also take figure PNGs. Gemini reads them with the same
model; NIM and Groq send them to a separate vision model (NIM_VISION_MODEL,
GROQ_VISION_MODEL), because their best text models are text-only.
"""

from __future__ import annotations

import base64
import logging
import re
import time
from collections.abc import Sequence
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


@dataclass(frozen=True)
class ImageInput:
    """A figure picture sent with the question."""

    label: str  # "Figure 7.1.1", so the prompt can say which image is which
    data: bytes
    mime: str = "image/png"

    def b64(self) -> str:
        return base64.b64encode(self.data).decode()

    def data_url(self) -> str:
        return f"data:{self.mime};base64,{self.b64()}"


class LLMClient(Protocol):
    name: str
    supports_images: bool  # False: the pipeline never sends images

    def complete_json(self, system: str, user: str, images: Sequence[ImageInput] = ()) -> LLMResponse: ...


def _openai_user_content(user: str, images: Sequence[ImageInput]) -> str | list[dict]:
    """Plain text, or text followed by the images in the OpenAI content-parts format."""
    if not images:
        return user
    return [{"type": "text", "text": user}] + [
        {"type": "image_url", "image_url": {"url": img.data_url()}} for img in images
    ]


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
        self.supports_images = True  # Gemini models read images themselves
        self.vision_name = self.name

    def complete_json(self, system: str, user: str, images: Sequence[ImageInput] = ()) -> LLMResponse:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        parts = [{"text": user}] + [{"inline_data": {"mime_type": i.mime, "data": i.b64()}} for i in images]
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
        }
        t0 = time.perf_counter()
        data = _post_with_retries(
            url,
            json=body,
            headers={"x-goog-api-key": self.api_key},
            timeout=self.timeout,
            retries=min(self.retries, 1) if images else self.retries,  # a failed image call falls back fast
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

    def __init__(
        self, api_key: str, model: str, timeout: float = 60, retries: int = 3, vision_model: str = ""
    ):
        self.api_key, self.model, self.timeout, self.retries = api_key, model, timeout, retries
        self.vision_model = vision_model
        self.name = f"groq/{model}"
        self.supports_images = bool(vision_model)
        self.vision_name = f"groq/{vision_model}" if vision_model else ""

    def complete_json(self, system: str, user: str, images: Sequence[ImageInput] = ()) -> LLMResponse:
        model = self.vision_model if images else self.model
        body = {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": _openai_user_content(user, images)},
            ],
        }
        return _openai_chat(
            "https://api.groq.com/openai/v1/chat/completions",
            self.api_key,
            body,
            provider="Groq",
            model=model,
            timeout=self.timeout,
            retries=min(self.retries, 1) if images else self.retries,  # a failed image call falls back fast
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
        self,
        api_key: str,
        model: str,
        base_url: str = NIM_HOSTED_URL,
        timeout: float = 60,
        retries: int = 3,
        vision_model: str = "",
    ):
        self.api_key, self.model, self.timeout, self.retries = api_key, model, timeout, retries
        self.vision_model = vision_model
        self.url = f"{base_url.rstrip('/')}/chat/completions"
        self.name = f"nim/{model}"
        self.supports_images = bool(vision_model)
        self.vision_name = f"nim/{vision_model}" if vision_model else ""

    def complete_json(self, system: str, user: str, images: Sequence[ImageInput] = ()) -> LLMResponse:
        model = self.vision_model if images else self.model
        body = {
            "model": model,
            "temperature": 0.0,
            "max_tokens": self.MAX_TOKENS,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": _openai_user_content(user, images)},
            ],
            "chat_template_kwargs": {"enable_thinking": False},
        }
        return _openai_chat(
            self.url,
            self.api_key,
            body,
            provider="NVIDIA NIM",
            model=model,
            timeout=self.timeout,
            retries=min(self.retries, 1) if images else self.retries,  # a failed image call falls back fast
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
        return GroqClient(
            settings.groq_api_key,
            settings.groq_model,
            settings.llm_timeout_s,
            settings.llm_max_retries,
            settings.groq_vision_model,
        )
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
            settings.nim_vision_model,
        )
    raise LLMError(f"unknown LLM_PROVIDER '{provider}' (use gemini, groq or nim)")
