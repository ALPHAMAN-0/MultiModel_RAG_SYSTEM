# Requirements Traceability Matrix

The requirements below come from the internship task brief as restated in `README.md` (the brief
itself is not in the repository): its nine "what you need to build" points, the required
`POST /ask` format and the optional bonus parts. A few more are inferred from the code. They were
traced against commit `a0db894` plus the uncommitted changes of 2026-12-11 (PDF pages restored,
both contents pages skipped, stricter number check).

**Status legend:** `Implemented` (code exists and does what the requirement says) ·
`Partial` (some of it exists) · `Not implemented` (stated but missing in code) ·
`Unverified` (code exists, but reading it cannot tell whether it works) · `Removed`
(dropped, kept for history).

## Functional requirements

| ID | Requirement | Source | Design | Implementation | Verification | Status |
|----|-------------|--------|--------|----------------|--------------|--------|
| FR-01 | The whole PDF is read: text, tables, figures and formulas; every block keeps its section and PDF page; the cover and both contents pages are skipped | `README.md` | [ADR-0002](../04-adr/0002-parse-the-pdf-by-layout-with-pymupdf.md), [§5](../02-arc42/05-building-block-view.md#level-2-inside-the-api-server) | `app/parser.py`, `app/tables.py`, `app/figures.py`, `app/text.py` | `tests/test_chunker.py` | Implemented |
| FR-02 | Each table keeps its rows and columns together, and every table and figure is linked to its number, caption, section and page | `README.md` | [ADR-0002](../04-adr/0002-parse-the-pdf-by-layout-with-pymupdf.md) | `app/tables.py`, `app/figures.py`, `app/chunker.py` | `tests/test_chunker.py` | Implemented |
| FR-03 | Every figure is searchable as text: caption, vision-model description and the text printed inside it; the descriptions are committed | `README.md` | [ADR-0005](../04-adr/0005-figures-as-descriptions-pictures-and-vision-answers.md) | `app/figures.py`, `app/chunker.py`, `scripts/describe_figures.py`, `data/figure_descriptions.json` | `tests/test_chunker.py` | Implemented |
| FR-04 | The book is cut into chunks of up to ~1200 characters, and no table, formula or worked example is cut in half | `README.md` | [ADR-0003](../04-adr/0003-chunk-by-structure-up-to-1200-characters.md) | `app/chunker.py` | `tests/test_chunker.py` | Implemented |
| FR-05 | Chunks are embedded into a FAISS index; a question gets the best 6 chunks from dense search, BM25 and picture search fused by RRF; a named table, figure or equation comes first | `README.md` | [ADR-0004](../04-adr/0004-hybrid-local-retrieval-with-faiss-and-bm25.md) | `app/store.py`, `app/indexing.py` | `tests/test_multimodal.py`, `tests/test_api.py` | Implemented |
| FR-06 | The LLM answers only from the retrieved chunks, and the reply cites the section, PDF page, type and label of each chunk used | `README.md` | [§6](../02-arc42/06-runtime-view.md#answering-a-calculation-question), [§8](../02-arc42/08-crosscutting-concepts.md#grounding-answers-only-from-the-book) | `app/pipeline.py`, `app/prompts.py`, `app/llm.py` | `tests/test_api.py` | Implemented |
| FR-07 | Calculations use the book's formula or model, the arithmetic is done in Python, and the working is shown | `README.md` | [ADR-0006](../04-adr/0006-do-arithmetic-in-python-from-llm-written-steps.md) | `app/calculator.py`, `app/pipeline.py`, `app/prompts.py` | `tests/test_calculator.py`, `tests/test_api.py` | Implemented |
| FR-08 | In a calculation answer, a sentence with a number that is neither an input (question or cited passage) nor the final result is removed, and the Python result is always stated | `README.md` | [ADR-0006](../04-adr/0006-do-arithmetic-in-python-from-llm-written-steps.md) | `app/pipeline.py`, `app/calculator.py` | `tests/test_api.py`, `tests/test_calculator.py` | Implemented |
| FR-09 | When the book has no answer, the reply says "I don't know" and `sources` is empty (missing label, similarity gate or the LLM) | `README.md` | [ADR-0007](../04-adr/0007-say-i-dont-know-in-three-layers.md), [§6](../02-arc42/06-runtime-view.md#saying-i-dont-know) | `app/pipeline.py`, `app/store.py`, `app/prompts.py` | `tests/test_api.py` | Implemented |
| FR-10 | A question based on something false is corrected with what the book says | `README.md` | [ADR-0007](../04-adr/0007-say-i-dont-know-in-three-layers.md) | `app/prompts.py` | None (no automated test) | Implemented |
| FR-11 | `POST /ask` takes `{"question"}` and returns exactly `{"answer", "sources": [{"section", "page", "type", "label"}]}`, with `page` the PDF page | `README.md` | [§3](../02-arc42/03-context-and-scope.md#technical-context), [§2](../02-arc42/02-architecture-constraints.md#technical) | `app/main.py`, `app/schemas.py` | `tests/test_api.py` | Implemented |
| FR-12 | An empty, too long or wrong-type question gets a 422 with a readable message | `README.md` | [§8](../02-arc42/08-crosscutting-concepts.md#input-validation) | `app/schemas.py`, `app/main.py` | `tests/test_api.py` | Implemented |
| FR-13 | An LLM error gives 503 with the reason; a missing or unreadable PDF leaves the server running with `/health` explaining and `/ask` returning 503; any other error gives a JSON 500 | `README.md` | [§8](../02-arc42/08-crosscutting-concepts.md#error-handling), [§6](../02-arc42/06-runtime-view.md#starting-the-server) | `app/main.py`, `app/llm.py`, `app/parser.py` | `tests/test_api.py`, `tests/test_chunker.py`, `tests/test_llm.py` | Implemented |
| FR-14 | At least 20 test questions (35: 7 each for text, tables, figures, calculations and not-in-book) are run and graded for answer, source and retrieval | `README.md` | [§8](../02-arc42/08-crosscutting-concepts.md#testing-approach) | `eval/run_eval.py`, `eval/questions.json` | None (no automated test) | Implemented |
| FR-15 | Figure pictures are searched with jina-clip-v1, and the PNG of a top figure is sent to a vision LLM, with a text-only retry if that fails | `README.md` | [ADR-0005](../04-adr/0005-figures-as-descriptions-pictures-and-vision-answers.md), [§6](../02-arc42/06-runtime-view.md#answering-with-a-figure-picture) | `app/images.py`, `app/store.py`, `app/pipeline.py`, `app/llm.py` | `tests/test_multimodal.py` | Implemented |
| FR-16 | Chat history is kept per session; a short follow-up is searched together with the previous question; history can be read and cleared | `README.md` | [§5](../02-arc42/05-building-block-view.md#level-2-inside-the-api-server) | `app/history.py`, `app/pipeline.py`, `app/main.py` | `tests/test_history.py`, `tests/test_api.py` | Implemented |
| FR-17 | Answers can be streamed as server-sent events | `README.md` | [§6](../02-arc42/06-runtime-view.md#answering-with-a-figure-picture) | `app/streaming.py`, `app/main.py` | `tests/test_api.py` | Implemented |
| FR-18 | A web page shows the answer, the sources and the matching table or figure | `README.md` | [C4 Level 2](../03-c4-model/02-container.md) | `static/`, `app/streaming.py` | `tests/test_api.py` | Implemented |
| FR-19 | Speed and cost are tracked per answer and in total at `GET /metrics` | `README.md` | [§8](../02-arc42/08-crosscutting-concepts.md#logging-and-monitoring) | `app/metrics.py`, `app/main.py` | `tests/test_api.py` | Implemented |
| FR-20 | `GET /health` reports whether the index is loaded, which LLM and vision model are configured, and what is wrong | `README.md` | [§6](../02-arc42/06-runtime-view.md#starting-the-server) | `app/main.py`, `app/schemas.py` | `tests/test_api.py` | Implemented |
| FR-21 | The LLM provider (Gemini, Groq or NVIDIA NIM) is chosen by an environment variable | `README.md` | [§7](../02-arc42/07-deployment-view.md#configuration) | `app/llm.py`, `app/config.py` | `tests/test_llm.py`, `tests/test_multimodal.py` | Implemented |
| FR-22 | The chatbot runs with Docker Compose, with both embedding models built into the image | `README.md` | [C4 Deployment](../03-c4-model/05-deployment.md), [§7](../02-arc42/07-deployment-view.md#infrastructure) | `Dockerfile`, `docker-compose.yml` | None (no automated test) | Implemented |
| FR-23 | One Kaggle notebook runs and tests the whole project | `README.md` | [C4 Deployment](../03-c4-model/05-deployment.md) | `scripts/make_kaggle_notebook.py`, `notebooks/kaggle_test.ipynb` | None (no automated test) | Implemented |
| FR-24 | A script shows what the parser extracts, page by page | `README.md` | [ADR-0002](../04-adr/0002-parse-the-pdf-by-layout-with-pymupdf.md) | `scripts/inspect_pages.py` | None (no automated test) | Implemented |

## Non-functional requirements

| ID | Requirement | Source | Design | Implementation | Verification | Status |
|----|-------------|--------|--------|----------------|--------------|--------|
| NFR-01 | The LLM key is read from an environment variable and never committed; `.env.example` has placeholders only | `README.md` | [§8](../02-arc42/08-crosscutting-concepts.md#configuration) | `app/config.py`, `.env.example`, `.gitignore` | None (no automated test) | Implemented |
| NFR-02 | The chatbot runs without a vision model, on the CPU without PyTorch, and in Docker without internet except for the LLM | `README.md` | [ADR-0005](../04-adr/0005-figures-as-descriptions-pictures-and-vision-answers.md), [ADR-0004](../04-adr/0004-hybrid-local-retrieval-with-faiss-and-bm25.md) | `data/figure_descriptions.json`, `app/store.py`, `app/images.py`, `Dockerfile` | None (no automated test) | Implemented |
| NFR-03 | LLM calls are retried on 429, 5xx and timeouts with backoff; a failed picture request falls back to text; a missing PDF or broken index does not crash the server | `README.md` | [§8](../02-arc42/08-crosscutting-concepts.md#error-handling) | `app/llm.py`, `app/pipeline.py`, `app/main.py` | `tests/test_llm.py`, `tests/test_multimodal.py`, `tests/test_api.py` | Implemented |
| NFR-04 | LLM-written expressions are evaluated without `eval`, through an AST whitelist with limits on length, steps and exponents | `README.md` | [ADR-0006](../04-adr/0006-do-arithmetic-in-python-from-llm-written-steps.md) | `app/calculator.py` | `tests/test_calculator.py` | Implemented |
| NFR-05 | Input is validated (question length, `session_id` pattern), and the web page inserts server text only as text nodes | Inferred from code | [§8](../02-arc42/08-crosscutting-concepts.md#input-validation) | `app/schemas.py`, `app/main.py`, `static/app.js` | `tests/test_api.py` | Implemented |
| NFR-06 | An index saved with another embedding model, image model or index format is rebuilt, not loaded | Inferred from code | [§8](../02-arc42/08-crosscutting-concepts.md#persistence) | `app/store.py`, `app/indexing.py` | `tests/test_multimodal.py` | Implemented |
| NFR-07 | Tests run without an API key and without an embedding model; tests on the real PDF skip when it is missing | `README.md` | [§8](../02-arc42/08-crosscutting-concepts.md#testing-approach) | `tests/conftest.py` | `tests/test_api.py` | Implemented |
| NFR-08 | Blocking work (embedding, LLM call) runs in FastAPI's thread pool, and search uses an exact in-memory index | Inferred from code | [§8](../02-arc42/08-crosscutting-concepts.md#concurrency), [ADR-0004](../04-adr/0004-hybrid-local-retrieval-with-faiss-and-bm25.md) | `app/main.py`, `app/store.py` | None (no automated test) | Implemented |

## Coverage summary

| Measure | Count |
|---------|-------|
| Requirements | 32 (24 FR, 8 NFR) |
| With an automated test | 24 (19 FR, 5 NFR) |
| Implemented / Partial / Not implemented / Unverified / Removed | 32 / 0 / 0 / 0 / 0 |

## Gaps

- **No automated test:** FR-10, FR-14, FR-22, FR-23, FR-24, NFR-01, NFR-02, NFR-08. FR-10 (false
  premises) is checked only by the LLM evaluation (questions T6 and T7 in `eval/questions.json`),
  and T7 failed in one run of 2026-12-11.
- **Depends on the LLM:** FR-07 is implemented, but the LLM still chooses the formula: the fraud
  question C3 is right in about 2 of 5 tries and C6 sometimes uses the rounded 1.5
  (`TEST_REPORT.md`).
- **Not measured live:** the vision part of FR-15 is covered by unit tests only; the hosted vision
  models returned 503 during the evaluation.
- **Web page:** FR-18 is tested through the `/chat` and stream payloads, not in a browser.
