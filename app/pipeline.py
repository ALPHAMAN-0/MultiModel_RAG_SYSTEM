"""Question -> retrieval -> LLM -> Python arithmetic -> answer with sources."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field

from app.calculator import CalculationError, Step, fill_placeholders, render_working, run_steps
from app.config import Settings
from app.history import ChatHistory
from app.llm import LLMClient, LLMError
from app.metrics import Metrics, estimate_cost
from app.prompts import SYSTEM_PROMPT, build_user_prompt
from app.store import Hit, VectorStore

log = logging.getLogger(__name__)

NOT_IN_BOOK = "I don't know. The book does not cover this question."
IDK = re.compile(r"^\s*i don['’]t know", re.I)


@dataclass
class Retrieval:
    question: str
    query: str
    hits: list[Hit]
    history: list[tuple[str, str]]
    ms: float
    # judged on the question alone, not on the follow-up query (which borrows the last question)
    gate_similarity: float = 0.0
    named_label: bool = False


@dataclass
class AnswerResult:
    answer: str
    sources: list[dict]
    answerable: bool
    hits: list[Hit] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)
    usage: dict = field(default_factory=dict)
    raw_llm: dict = field(default_factory=dict)

    def api_dict(self) -> dict:
        return {"answer": self.answer, "sources": self.sources}


def parse_llm_json(text: str) -> dict:
    """The models are asked for JSON only, but strip ```json fences just in case."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise LLMError("the LLM did not reply with JSON") from None
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            raise LLMError("the LLM replied with invalid JSON") from exc
    if not isinstance(data, dict) or "answer" not in data:
        raise LLMError("the LLM reply has no 'answer' field")
    return data


def source_of(hit: Hit) -> dict:
    c = hit.chunk
    return {"section": c.section, "page": c.page, "type": c.type, "label": c.label}


def _pick_sources(ids: list, hits: list[Hit]) -> list[Hit]:
    chosen = []
    for raw in ids or []:
        m = re.search(r"\d+", str(raw))
        if m and 1 <= int(m.group()) <= len(hits):
            hit = hits[int(m.group()) - 1]
            if hit not in chosen:
                chosen.append(hit)
    return chosen


class RAGPipeline:
    def __init__(
        self,
        store: VectorStore,
        llm: LLMClient | None,
        settings: Settings,
        history: ChatHistory | None = None,
        metrics: Metrics | None = None,
    ):
        self.store, self.llm, self.settings = store, llm, settings
        self.history = history
        self.metrics = metrics or Metrics()

    # ------------------------------------------------------------------ steps

    def retrieve(self, question: str, session_id: str | None = None) -> Retrieval:
        t0 = time.perf_counter()
        history = self.history.recent(session_id, 3) if (self.history and session_id) else []
        query = question
        if history and len(question.split()) < 10:  # "and for lasso?" needs the last question
            query = f"{history[-1][0]} {question}"
        hits = self.store.search(query, k=self.settings.top_k)
        own = hits if query == question else self.store.search(question, k=self.settings.top_k)
        return Retrieval(
            question,
            query,
            hits,
            history,
            (time.perf_counter() - t0) * 1000,
            gate_similarity=max((h.similarity for h in own), default=0.0),
            named_label=any(h.forced for h in own),
        )

    def is_off_topic(self, r: Retrieval) -> bool:
        """Nothing in the book is even close: answer without spending an LLM call."""
        return not r.named_label and r.gate_similarity < self.settings.min_similarity

    def generate(self, r: Retrieval) -> AnswerResult:
        if not r.hits or self.is_off_topic(r):
            return AnswerResult(NOT_IN_BOOK, [], False, r.hits, timings_ms={"retrieval": r.ms, "llm": 0.0})
        if self.llm is None:
            raise LLMError("no LLM is configured (set GEMINI_API_KEY, GROQ_API_KEY or NVIDIA_API_KEY in .env)")

        resp = self.llm.complete_json(SYSTEM_PROMPT, build_user_prompt(r.question, r.hits, r.history))
        data = parse_llm_json(resp.text)
        answer = data.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise LLMError("the LLM returned an empty answer")
        answer = answer.strip()
        answerable = _as_bool(data.get("answerable"), default=not IDK.match(answer))
        if IDK.match(answer):  # an "I don't know" answer never cites anything
            answerable = False
        steps: list[Step] = []

        if answerable:
            calc = data.get("calculation") or {}
            if isinstance(calc, dict) and calc.get("steps"):
                try:
                    steps = run_steps(calc["steps"])
                    answer = f"{fill_placeholders(answer, steps)}\n\n{render_working(steps)}"
                except CalculationError as exc:
                    log.warning("calculation failed: %s (%s)", exc, calc)
                    answer += f"\n\n(The calculation could not be completed: {exc}.)"
            answer = re.sub(r"\{\{\s*\w+\s*\}\}", "[value missing]", answer)
            used = _pick_sources(data.get("sources", []), r.hits) or r.hits[:1]
            sources = _unique([source_of(h) for h in used])
        else:
            if not IDK.match(answer):
                answer = f"I don't know. {answer}"
            sources = []

        cost = estimate_cost(
            resp.input_tokens, resp.output_tokens, self.settings.price_in_per_m, self.settings.price_out_per_m
        )
        return AnswerResult(
            answer=answer,
            sources=sources,
            answerable=answerable,
            hits=r.hits,
            steps=steps,
            timings_ms={"retrieval": round(r.ms, 1), "llm": round(resp.latency_ms, 1)},
            usage={
                "model": resp.model,
                "input_tokens": resp.input_tokens,
                "output_tokens": resp.output_tokens,
                "cost_usd": round(cost, 6),
            },
            raw_llm=data,
        )

    # ------------------------------------------------------------------ all in one

    def ask(self, question: str, session_id: str | None = None) -> AnswerResult:
        t0 = time.perf_counter()
        try:
            result = self.generate(self.retrieve(question, session_id))
        except LLMError:
            self.metrics.record_error()
            raise
        self.finish(question, session_id, result, t0)
        return result

    def finish(self, question: str, session_id: str | None, result: AnswerResult, t0: float) -> None:
        result.timings_ms["total"] = round((time.perf_counter() - t0) * 1000, 1)
        self.metrics.record(latency_ms=result.timings_ms["total"], answerable=result.answerable, usage=result.usage)
        if self.history and session_id:
            self.history.add(session_id, question, result.answer, result.sources)


def _as_bool(value, default: bool) -> bool:
    """JSON true/false, or the strings "true"/"false" that some models send."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    return default


def _unique(sources: list[dict]) -> list[dict]:
    seen, out = set(), []
    for s in sources:
        key = (s["section"], s["page"], s["type"], s["label"])
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out
