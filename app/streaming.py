"""Server-sent events for the web page.

What streams, honestly: the stages (searching, asking the LLM), the passages
found (before the LLM has answered), then the answer in small pieces. The answer
is not streamed token by token from the LLM, because the reply is JSON that we
must check and run through the calculator before any number can be shown.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterator

from app.llm import LLMError
from app.pipeline import AnswerResult, RAGPipeline, source_of


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def chat_payload(result: AnswerResult, session_id: str | None) -> dict:
    """The /chat response body: /ask's fields plus evidence, working, timing and cost."""
    evidence = []
    for s in result.sources:
        hit = next((h for h in result.hits if source_of(h) == s), None)
        if hit is None or hit.chunk.type not in ("table", "figure"):
            continue
        c = hit.chunk
        evidence.append(
            {
                "label": c.label,
                "type": c.type,
                "page": c.printed_page,
                "caption": c.extra.get("caption", ""),
                "image_url": f"/figures/{c.extra['image']}" if c.type == "figure" else None,
                "markdown": c.extra.get("markdown") if c.type == "table" else None,
            }
        )
    return {
        "answer": result.answer,
        "sources": result.sources,
        "answerable": result.answerable,
        "session_id": session_id,
        "calculation": [vars(s) for s in result.steps],
        "evidence": evidence,
        "timings_ms": result.timings_ms,
        "usage": result.usage,
        "images_read": result.images,
    }


log = logging.getLogger(__name__)


def stream_answer(pipeline: RAGPipeline, question: str, session_id: str | None) -> Iterator[str]:
    """The HTTP 200 is already sent when this runs, so every failure must become an
    `error` event; otherwise the page would just see the stream cut off."""
    t0 = time.perf_counter()
    try:
        yield sse("status", {"stage": "Searching the book"})
        retrieval = pipeline.retrieve(question, session_id)
        yield sse("retrieved", {"passages": [source_of(h) for h in retrieval.hits]})
        yield sse("status", {"stage": "Writing the answer"})
        result = pipeline.generate(retrieval)
        pipeline.finish(question, session_id, result, t0)
    except LLMError as exc:
        pipeline.metrics.record_error()
        yield sse("error", {"detail": f"The language model is unavailable: {exc}"})
        return
    except Exception:
        log.exception("stream failed")
        pipeline.metrics.record_error()
        yield sse("error", {"detail": "Internal error while answering. Please try again."})
        return

    words = re.findall(r"\S+\s*", result.answer)
    for i in range(0, len(words), 4):
        yield sse("answer", {"delta": "".join(words[i : i + 4])})
    yield sse("done", chat_payload(result, session_id))
