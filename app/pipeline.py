"""Question -> retrieval -> LLM -> Python arithmetic -> answer with sources."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field

from app.calculator import (
    CalculationError,
    Step,
    drop_unverified,
    fill_placeholders,
    format_number,
    is_known,
    numbers_in,
    render_working,
    run_steps,
)
from app.config import Settings
from app.history import ChatHistory
from app.images import image_bytes
from app.llm import ImageInput, LLMClient, LLMError, LLMResponse
from app.metrics import Metrics, estimate_cost
from app.prompts import SYSTEM_PROMPT, build_user_prompt
from app.store import Hit, VectorStore, named_labels

log = logging.getLogger(__name__)

NOT_IN_BOOK = "I don't know. The book does not cover this question."
IDK = re.compile(r"^\s*i don['’]t know", re.I)
# A figure's picture is sent to the vision LLM when the question names the figure, or when the
# figure is among the 3 best passages AND matches the question almost as well as the best one.
# On the test questions this sends exactly the right figure for every figure question.
VISION_TOP = 3
VISION_MARGIN = 0.05
PLACEHOLDER = re.compile(r"\{\{\s*\w+\s*\}\}")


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
    # the question names only tables/figures/equations the book does not have ("Table 9.9.9")
    missing_labels: list[str] = field(default_factory=list)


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
    images: list[str] = field(default_factory=list)  # figures whose picture the LLM was shown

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
    for raw in ids if isinstance(ids, list) else []:
        m = re.search(r"\d+", str(raw))
        if m and 1 <= int(m.group()) <= len(hits):
            hit = hits[int(m.group()) - 1]
            if hit not in chosen:
                chosen.append(hit)
        else:
            log.warning("the LLM cited an unknown passage %r", raw)
    return chosen


def _sources_named_in(answer: str, hits: list[Hit]) -> list[Hit]:
    """When the LLM cites no valid passage: the retrieved tables/figures the answer names,
    else the retrieved passages on a page the answer names."""
    text = answer.lower()
    named = [h for h in hits if h.chunk.label and h.chunk.label.lower() in text]
    if named:
        return named
    pages = {int(p) for p in re.findall(r"\b(?:pages?|p\.)\s*(\d+)", text)}
    return [h for h in hits if h.chunk.page in pages]


def _only_computed_numbers(
    answer: str, steps: list[Step], formula: str | None, question: str, cited: list[Hit]
) -> str:
    """Fill the {{placeholders}} with Python's results, keep only the sentences whose numbers
    are allowed, and make sure the Python result is stated.

    The check runs before the placeholders are filled. A number the LLM wrote out itself must
    be an input (in the question or in a passage the answer cites) or the final result; an
    intermediate result may only come through a placeholder (rule 6). Checked after filling,
    against all retrieved passages and every step value, "two years multiply the odds by about
    0.50" passed: 0.50 was the one-year factor exp(-0.7) = 0.4966, and "0.5" was also in an
    unrelated passage."""
    passages = [f"{h.chunk.section} page {h.chunk.page} {h.chunk.label} {h.chunk.text}" for h in cited]
    context = " ".join([question, formula or "", *passages, *(s.expression for s in steps)])
    inputs = [v for _, v, _ in numbers_in(context)]
    final = steps[-1]
    prose, bad = drop_unverified(answer, inputs + [final.value])
    if bad:
        log.warning("dropped sentences with numbers the LLM wrote itself: %s", bad)
    prose = fill_placeholders(prose, steps)
    # stated = a number that matches the result and is not just an input (the "1" in 1 / (1 + e^-z))
    if not any(is_known(v, d, [final.value]) and not is_known(v, d, inputs) for _, v, d in numbers_in(prose)):
        unit = f" {final.unit}" if final.unit else ""
        prose = f"Result (computed in Python): {final.name} = {format_number(final.value)}{unit}. {prose}".strip()
    return prose


def _calculation_failed(formula: str | None, exc: Exception) -> str:
    """No number at all is better than a confident answer with a hole in it."""
    text = (
        "The book has what is needed for this calculation, but the calculation could not be "
        f"completed ({exc}), so no number is given rather than a guess."
    )
    if formula and formula.strip():
        text += f"\nFormula from the book: {formula.strip()[:300]}"
    return text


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
        missing = self.store.labels_not_in_book(question)
        if len(missing) < len(named_labels(question)):  # one of them is in the book: let the LLM answer
            missing = []
        return Retrieval(
            question,
            query,
            hits,
            history,
            (time.perf_counter() - t0) * 1000,
            gate_similarity=max((h.similarity for h in own), default=0.0),
            named_label=any(h.forced for h in own),
            missing_labels=missing,
        )

    def select_images(self, r: Retrieval) -> list[tuple[int, ImageInput]]:
        """(passage number, picture) of the figures worth showing to a vision LLM."""
        if not (self.settings.vision and self.llm is not None and getattr(self.llm, "supports_images", False)):
            return []
        chosen: list[tuple[int, ImageInput]] = []
        best = max((h.similarity for h in r.hits), default=0.0)
        for i, h in enumerate(r.hits):
            c = h.chunk
            if len(chosen) >= self.settings.max_images:
                break
            close = i < VISION_TOP and best - h.similarity <= VISION_MARGIN
            if c.type != "figure" or not c.extra.get("image") or not (h.forced or close):
                continue
            try:
                chosen.append((i + 1, ImageInput(c.label, image_bytes(self.settings.figures_dir / c.extra["image"]))))
            except Exception as exc:  # a missing or broken PNG only costs the picture, never the answer
                log.warning("cannot read the picture of %s: %s", c.label, exc)
        return chosen

    def _ask_llm(self, r: Retrieval) -> tuple[LLMResponse, dict, list[str]]:
        """Ask with the figure pictures if there are any. If the vision call fails or its reply
        is not usable JSON, ask again with the text passages only."""
        picked = self.select_images(r)
        if picked:
            prompt = build_user_prompt(r.question, r.hits, r.history, [(img.label, n) for n, img in picked])
            try:
                resp = self.llm.complete_json(SYSTEM_PROMPT, prompt, [img for _, img in picked])
                data = parse_llm_json(resp.text)
                if not isinstance(data.get("answer"), str) or not data["answer"].strip():
                    raise LLMError("the vision model returned an empty answer")
                return resp, data, [img.label for _, img in picked]
            except LLMError as exc:
                log.warning("vision request failed (%s); answering from the text passages only", exc)
        resp = self.llm.complete_json(SYSTEM_PROMPT, build_user_prompt(r.question, r.hits, r.history))
        return resp, parse_llm_json(resp.text), []

    def is_off_topic(self, r: Retrieval) -> bool:
        """Nothing in the book is even close: answer without spending an LLM call."""
        return not r.named_label and r.gate_similarity < self.settings.min_similarity

    def generate(self, r: Retrieval) -> AnswerResult:
        if not r.hits or self.is_off_topic(r):
            return AnswerResult(NOT_IN_BOOK, [], False, r.hits, timings_ms={"retrieval": r.ms, "llm": 0.0})
        if r.missing_labels:  # the passages found are about something else; the LLM could only guess
            answer = f"I don't know. The book has no {' or '.join(r.missing_labels)}."
            return AnswerResult(answer, [], False, r.hits, timings_ms={"retrieval": r.ms, "llm": 0.0})
        if self.llm is None:
            raise LLMError("no LLM is configured (set GEMINI_API_KEY, GROQ_API_KEY or NVIDIA_API_KEY in .env)")

        resp, data, images = self._ask_llm(r)
        answer = data.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise LLMError("the LLM returned an empty answer")
        answer = answer.strip()
        answerable = _as_bool(data.get("answerable"), default=not IDK.match(answer))
        if IDK.match(answer):  # an "I don't know" answer never cites anything
            answerable = False
        steps: list[Step] = []

        if answerable:
            used = _pick_sources(data.get("sources"), r.hits)
            calc = data.get("calculation") or {}
            if isinstance(calc, dict) and calc.get("steps"):
                formula = calc.get("formula") if isinstance(calc.get("formula"), str) else None
                try:
                    steps = run_steps(calc["steps"])
                except CalculationError as exc:
                    log.warning("calculation failed: %s (%s)", exc, calc)
                    answer = _calculation_failed(formula, exc)
                else:
                    # numbers are checked against the passages the answer cites (all, if it cites none)
                    prose = _only_computed_numbers(answer, steps, formula, r.question, used or r.hits)
                    answer = f"{prose}\n\n{render_working(steps, formula)}"
            if PLACEHOLDER.search(answer):
                log.warning("the answer uses a value that was never computed: %r", answer)
                answer = PLACEHOLDER.sub("[value missing]", answer)
            if not used:
                used = _sources_named_in(answer, r.hits) or r.hits[:1]
                log.warning("the LLM cited no valid passage; citing %s instead", [h.chunk.id for h in used])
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
            images=images,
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
