"""Shared test helpers: a fake vector store and a fake LLM, so API tests need no
PDF, no embedding model and no API key."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from app import llm
from app.chunker import Chunk
from app.config import settings
from app.llm import LLMError, LLMResponse
from app.store import Hit, unknown_labels

PDF = settings.pdf_path
needs_pdf = pytest.mark.skipif(not Path(PDF).exists(), reason="book PDF not in data/")


def chunk(cid="c001", text="Ridge rarely sets weights to zero.", section="3.5 Regularisation", page=18,
          type="text", label="", **extra) -> Chunk:
    return Chunk(id=cid, text=text, section=section, page=page, type=type, label=label, extra=extra)


TABLE = chunk("c050", "Table 3.5.1 ... | Sets weights exactly to zero | no | no | yes |", type="table",
              label="Table 3.5.1", caption="Ordinary, ridge and lasso regression compared.",
              markdown="| | OLS | Ridge | Lasso |\n|---|---|---|---|\n| Sets weights exactly to zero | no | no | yes |")
FIGURE = chunk("c060", "Figure 7.1.1. A two-level decision tree...", section="7.1 Decision Trees", page=33,
               type="figure", label="Figure 7.1.1", caption="A two-level decision tree for loan approval.",
               image="figure-7-1-1.png")
TEXT = chunk("c010", "A model for house prices ... intercept of 40, weight 2.1 on area, -1.5 on age.",
             section="3.2 Fitting by Least Squares", page=16)


class FakeStore:
    def __init__(self, chunks=(TABLE, FIGURE, TEXT), similarity=0.8):
        self.chunks = list(chunks)
        self.similarity = similarity
        self.meta = {"embed_model": "fake", "chunks": len(self.chunks)}
        self.queries: list[str] = []

    def search(self, query: str, k: int = 6) -> list[Hit]:
        self.queries.append(query)
        return [Hit(replace(c), 0.03, self.similarity, 5.0) for c in self.chunks[:k]]

    def labels_not_in_book(self, text: str) -> list[str]:
        return unknown_labels(text, {c.label.lower() for c in self.chunks if c.label})


class FakeLLM:
    name = "fake/llm"
    vision_name = "fake/vision"

    def __init__(self, reply: dict | str | Exception | None = None, *, supports_images: bool = False,
                 vision_reply: dict | str | Exception | None = None):
        self.supports_images = supports_images
        self.vision_reply = vision_reply  # used instead of reply when images are sent (None: same reply)
        self.reply = reply if reply is not None else {
            "answerable": True,
            "answer": "No. Only lasso sets weights exactly to zero (Table 3.5.1, page 18).",
            "calculation": None,
            "sources": ["S1"],
        }
        self.calls: list[tuple[str, str]] = []
        self.images: list[list] = []  # the images sent with each call

    def complete_json(self, system: str, user: str, images=()) -> LLMResponse:
        self.calls.append((system, user))
        self.images.append(list(images))
        reply = self.vision_reply if images and self.vision_reply is not None else self.reply
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return LLMResponse(text=text, model="fake-vision" if images else "fake", input_tokens=1000,
                           output_tokens=100, latency_ms=5.0)


@pytest.fixture
def fake_post(monkeypatch):
    """Replace httpx.post in app/llm.py: record each request and answer with the queued replies."""
    calls: list[dict] = []
    replies: list[httpx.Response] = []

    def post(url, json, headers, timeout):
        calls.append({"url": url, "json": json, "headers": headers})
        return replies.pop(0)

    monkeypatch.setattr(llm.httpx, "post", post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    return calls, replies


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def fake_store() -> FakeStore:
    return FakeStore()


__all__ = ["FakeLLM", "FakeStore", "LLMError", "chunk", "needs_pdf", "TABLE", "FIGURE", "TEXT"]
