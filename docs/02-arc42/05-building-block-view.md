# 5. Building Block View

How the system is divided into parts, from the top level down.

## Level 1: the whole system

The PDF Chatbot is one Python server (the API Server) with a static Web Page, a set of Offline
Scripts that reuse the server's modules, and file-based data stores. Diagram:
[C4 Level 2](../03-c4-model/02-container.md).

| Building block | Responsibility | Source path |
|----------------|----------------|-------------|
| API Server | All endpoints and the whole answer pipeline | `app/` |
| Web Page | Chat UI: streaming, sources, evidence, history, health and metrics | `static/` |
| Offline Scripts | Build the index, render and describe figures, inspect pages, build the Kaggle notebook | `scripts/` |
| Evaluation | 35 test questions and the grader | `eval/` |
| Search Index | Chunks, vectors and metadata, written by `VectorStore.save` | index folder, generated, not in git |
| Figure Files | Figure PNGs (generated) and the committed descriptions | `data/figure_descriptions.json` |
| Chat History DB | SQLite file (generated) | `app/history.py` |
| Tests | Unit and API tests with a fake store and a fake LLM | `tests/` |
| Kaggle notebook | The whole project in one notebook | `notebooks/kaggle_test.ipynb` |

## Level 2: inside the API Server

Diagrams: [C4 Level 3, API Server](../03-c4-model/03-component.md#api-server).

| Building block | Responsibility | Source path |
|----------------|----------------|-------------|
| HTTP API | App factory, lifespan, endpoints, validation and error handlers | `app/main.py`, `app/schemas.py` |
| Streaming | Server-sent events and the `/chat` payload | `app/streaming.py` |
| RAG Pipeline | Retrieve, gate, ask the LLM, calculate, choose sources, save history | `app/pipeline.py` |
| Prompt Builder | System rules and numbered passages | `app/prompts.py` |
| Calculator | Safe evaluation of steps; checking written-out numbers | `app/calculator.py` |
| LLM Client | Gemini, Groq and NIM clients with retries | `app/llm.py` |
| Vector Store | FAISS, BM25, fusion, labels, save and load | `app/store.py` |
| Image Search | jina-clip-v1 embeddings of figure pictures | `app/images.py` |
| Indexer | Load or build the index; render missing PNGs | `app/indexing.py` |
| PDF Parser | Blocks, sections, tables, figures, equations, hyphen joining | `app/parser.py`, `app/tables.py`, `app/figures.py`, `app/text.py` |
| Chunker | `Chunk` records with a location header | `app/chunker.py` |
| Chat History | SQLite turns per session | `app/history.py` |
| Metrics | Latency, tokens and estimated cost | `app/metrics.py` |
| Settings | Every setting from the environment | `app/config.py` |

## Important interfaces

| Interface | Between | Shape |
|-----------|---------|-------|
| `RAGPipeline.ask(question, session_id) -> AnswerResult` | HTTP API → RAG Pipeline | `AnswerResult.api_dict()` is the `/ask` body |
| `VectorStore.search(query, k) -> list[Hit]` | RAG Pipeline → Vector Store | Hits with fused score, cosine similarity, BM25 score, forced flag |
| `LLMClient.complete_json(system, user, images) -> LLMResponse` | RAG Pipeline → LLM Client | A protocol implemented by `GeminiClient`, `GroqClient`, `NIMClient` |
| The LLM's JSON reply | LLM Provider → RAG Pipeline | `{"answerable", "answer", "calculation": {"formula", "steps"}, "sources": ["S1", ...]}` |
| `run_steps(steps) -> list[Step]` | RAG Pipeline → Calculator | Each step `{"name", "expression", "unit"}` |
| `load_or_build(settings) -> VectorStore` | HTTP API startup → Indexer | Raises `PDFReadError` for a missing or unreadable PDF |

The data classes passed between these blocks are on [C4 Level 4](../03-c4-model/04-code.md).

**Evidence:** `app/main.py`, `app/pipeline.py`, `app/store.py`, `app/llm.py`, `app/calculator.py`,
`app/indexing.py`, `app/prompts.py`
