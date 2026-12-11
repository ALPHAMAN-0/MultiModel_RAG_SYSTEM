# 8. Crosscutting Concepts

Ideas that apply across several building blocks.

## Domain model

The book travels through a chain of dataclasses: `Document` → `Block` (with `Table` and `Figure`)
→ `Chunk` → `Hit` → `Retrieval` → `AnswerResult` (with `Step`). A chunk's `page` is always the
PDF page (1–48), as the task's API format requires. See [C4 Level 4](../03-c4-model/04-code.md).
Source: `app/parser.py`, `app/chunker.py`, `app/store.py`, `app/pipeline.py`.

## Grounding: answers only from the book

The prompt tells the LLM to use only the numbered passages, to reply `"answerable": false` when a
fact is missing, to correct false premises, and how to read tables, figures and calculations.
The code enforces what it can: an "I don't know" answer never has sources, sources must be
passages that were retrieved, and a calculation's numbers are checked (see
[ADR-0006](../04-adr/0006-do-arithmetic-in-python-from-llm-written-steps.md) and
[ADR-0007](../04-adr/0007-say-i-dont-know-in-three-layers.md)).
Source: `app/prompts.py`, `app/pipeline.py`.

## Persistence

No database server. The Search Index is a set of files (`faiss.index`, `image.index`,
`chunks.json`, `meta.json`). `meta.json` records the index format, the embedding models and the
PDF's SHA-256; an index from another format or model is rebuilt instead of loaded. Chat history is
one SQLite table `turns`. Figure PNGs are rendered again from the PDF when missing.
Source: `app/store.py`, `app/indexing.py`, `app/history.py`.

## Input validation

Pydantic models check the request: the question is trimmed, must not be empty and must be at most
`MAX_QUESTION_CHARS` long; `session_id` must match `^[A-Za-z0-9_-]{1,64}$`. Validation errors
become a 422 with one readable message. The web page inserts server text only as text nodes.
Source: `app/schemas.py`, `app/main.py`, `static/app.js`.

## Error handling

`LLMError` (no key, quota, outage, empty or broken reply) becomes a 503 with the reason; any other
exception becomes a JSON 500 (or an `error` event in the stream). A missing or unreadable PDF or a
broken index does not stop the server: it starts degraded, `/health` explains, `/ask` returns 503.
LLM calls are retried on 429, 5xx and timeouts with exponential backoff.
Source: `app/main.py`, `app/llm.py`, `app/streaming.py`, `app/parser.py`.

## Configuration

Every setting is read once from environment variables (and an optional `.env`) into a frozen
`Settings` dataclass. Keys are sent only in request headers (`x-goog-api-key`, or
`Authorization: Bearer`), not in URLs, and the retry warnings log only the status and the
provider's message. See
[§7 Configuration](07-deployment-view.md#configuration). Source: `app/config.py`.

## Logging and monitoring

Standard `logging` at INFO. Warnings record degraded starts, failed vision requests, dropped
sentences with unverified numbers and invalid citations. `GET /metrics` reports requests, latency
p50/p95, tokens and an estimated cost; `/chat` returns timing and token use per answer.
Source: `app/main.py`, `app/metrics.py`, `app/pipeline.py`.

## Concurrency

Endpoints are plain `def` functions, so FastAPI runs the blocking embedding and LLM calls in its
thread pool. The index is loaded once at startup in a worker thread. Source: `app/main.py`.

## Testing approach

`pytest` unit and API tests use a fake vector store and a fake LLM (`tests/conftest.py`), so they
need no key and no embedding model; tests on the real PDF are skipped when the PDF is missing.
`eval/run_eval.py` runs 35 questions (7 per category) through the real LLM and grades answers,
sources and retrieval; the results are in `TEST_REPORT.md`. There is no CI workflow.
Source: `tests/`, `eval/`.

**Evidence:** `app/`, `static/app.js`, `tests/conftest.py`, `eval/run_eval.py`
