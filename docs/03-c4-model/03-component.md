# C4 Level 3: Components

The modules inside the containers that have real internal structure. For developers who will
change the code.

## API Server

The API Server has two flows, drawn separately to keep each diagram readable: answering a
question, and building the Search Index from the Book PDF.

### Answering a question

```mermaid
flowchart TB
    web["<b>Web Page</b><br/>[Container]"]
    evaluator(["<b>Evaluator</b><br/>[Person]"])
    subgraph apiBoundary ["API Server [Container]"]
        http["<b>HTTP API</b><br/>[Component: FastAPI, Pydantic]<br/>Endpoints, input checks, error to status code"]
        stream["<b>Streaming</b><br/>[Component: server-sent events]<br/>Stages, passages, answer pieces; /chat payload"]
        pipeline["<b>RAG Pipeline</b><br/>[Component: Python]<br/>Search, I don't know gate, LLM call, arithmetic, sources"]
        prompts["<b>Prompt Builder</b><br/>[Component: Python]<br/>System rules and numbered passages"]
        calc["<b>Calculator</b><br/>[Component: Python ast]<br/>Evaluates the LLM's steps; checks written-out numbers"]
        llmc["<b>LLM Client</b><br/>[Component: httpx]<br/>Gemini, Groq or NIM; retries; JSON reply"]
        store["<b>Vector Store</b><br/>[Component: FAISS, rank-bm25]<br/>Dense + BM25 + picture ranking, RRF"]
        img["<b>Image Search</b><br/>[Component: jina-clip-v1, fastembed]<br/>Question vs. figure pictures"]
        hist["<b>Chat History</b><br/>[Component: sqlite3]<br/>Turns per session"]
        metrics["<b>Metrics</b><br/>[Component: Python]<br/>Latency, tokens, cost in memory"]
    end
    index[("<b>Search Index</b><br/>[Container]")]
    histdb[("<b>Chat History DB</b><br/>[Container: SQLite]")]
    llm["<b>LLM Provider</b><br/>[External System]"]

    web -->|"POST /ask/stream<br/>[SSE]"| http
    evaluator -->|"POST /ask<br/>[JSON/HTTP]"| http
    http -->|"Streams through"| stream
    http -->|"Asks"| pipeline
    stream -->|"Runs the steps of"| pipeline
    pipeline -->|"Finds the top 6 chunks in"| store
    store -->|"Ranks figure pictures with"| img
    store -->|"Is loaded from<br/>[FAISS, JSON]"| index
    pipeline -->|"Builds the prompt with"| prompts
    pipeline -->|"Sends prompt and pictures through"| llmc
    llmc -->|"Calls<br/>[JSON/HTTPS]"| llm
    pipeline -->|"Runs the steps in"| calc
    pipeline -->|"Saves and reads turns in"| hist
    hist -->|"Reads and writes<br/>[SQL]"| histdb
    pipeline -->|"Records each request in"| metrics

    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class evaluator c4person
    class web,index,histdb c4container
    class http,stream,pipeline,prompts,calc,llmc,store,img,hist,metrics c4component
    class llm c4external
    style apiBoundary fill:none,stroke:#444444,stroke-dasharray:5 5
```

### Building the index

At startup the Indexer loads the Search Index. If it is missing, or was saved with another
embedding model, image model or index format, it is built again (about a minute).

```mermaid
flowchart TB
    subgraph apiBoundary2 ["API Server [Container]"]
        indexer["<b>Indexer</b><br/>[Component: Python]<br/>Load or build the index; render missing PNGs"]
        parser["<b>PDF Parser</b><br/>[Component: PyMuPDF]<br/>Blocks, sections, tables, figures, equations"]
        chunker["<b>Chunker</b><br/>[Component: Python]<br/>One chunk per table, figure, worked example; text up to 1200 chars"]
        store2["<b>Vector Store</b><br/>[Component: FAISS, rank-bm25]<br/>Embeds and saves the chunks"]
        img2["<b>Image Search</b><br/>[Component: jina-clip-v1, fastembed]<br/>Embeds the figure PNGs"]
    end
    pdf[("<b>Book PDF</b><br/>[Container]")]
    figs[("<b>Figure Files</b><br/>[Container]")]
    index2[("<b>Search Index</b><br/>[Container]")]
    models[("<b>Model Cache</b><br/>[Container]")]

    indexer -->|"Parses with"| parser
    parser -->|"Reads<br/>[PyMuPDF]"| pdf
    indexer -->|"Reads descriptions, writes PNGs<br/>[JSON, PNG]"| figs
    indexer -->|"Cuts blocks with"| chunker
    indexer -->|"Builds and saves with"| store2
    store2 -->|"Embeds pictures with"| img2
    store2 -->|"Writes<br/>[FAISS, JSON]"| index2
    store2 -->|"Loads bge-small from<br/>[ONNX]"| models
    img2 -->|"Loads jina-clip-v1 from<br/>[ONNX]"| models

    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4component fill:#85bbf0,stroke:#5d82a8,color:#000000
    class pdf,figs,index2,models c4container
    class indexer,parser,chunker,store2,img2 c4component
    style apiBoundary2 fill:none,stroke:#444444,stroke-dasharray:5 5
```

### Elements

| Component | Source path | Responsibility |
|-----------|-------------|----------------|
| HTTP API | `app/main.py`, `app/schemas.py` | App factory and lifespan, endpoints, validation (422), `LLMError` to 503, other errors to JSON 500, degraded start |
| Streaming | `app/streaming.py` | Server-sent events for the web page; the `/chat` payload with evidence (table markdown, figure URL) |
| RAG Pipeline | `app/pipeline.py` | Retrieval (with the last question for short follow-ups), label check and similarity gate, picture selection, LLM call with text fallback, calculation, sources |
| Prompt Builder | `app/prompts.py` | The system rules (answer only from passages, I don't know, false premise, tables, figures, calculations) and the numbered passages |
| Calculator | `app/calculator.py` | AST-whitelisted evaluation of each step, the working text, and the check that written-out numbers are inputs or the final result |
| LLM Client | `app/llm.py` | `GeminiClient`, `GroqClient`, `NIMClient` over httpx; retries 429, 5xx and timeouts; removes inline thinking |
| Vector Store | `app/store.py` | FAISS flat index, BM25, reciprocal rank fusion, labels named in the question first, missing labels, index save and load |
| Image Search | `app/images.py` | jina-clip-v1 text and image encoders; picture bytes for the vision model |
| Chat History | `app/history.py` | SQLite table `turns`; recent turns for follow-ups |
| Metrics | `app/metrics.py` | Request counts, latency p50/p95, tokens and estimated cost |
| Indexer | `app/indexing.py` | `load_or_build`, `build_index`, rendering missing figure PNGs |
| PDF Parser | `app/parser.py`, `app/tables.py`, `app/figures.py`, `app/text.py` | Text blocks by font and position, contents pages skipped, table repair, figure regions and inner text, hyphen joining |
| Chunker | `app/chunker.py` | The `Chunk` records, with a "[Chapter, Section, page]" header |
| Settings | `app/config.py` | Every setting from environment variables or `.env` (not drawn: every component reads it) |

### Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| HTTP API | RAG Pipeline | `pipeline.ask(question, session_id)` | Python call (FastAPI thread pool) |
| Streaming | RAG Pipeline | `retrieve`, then `generate`, then `finish`, sending an event after each | Python call |
| RAG Pipeline | Vector Store | `search(query, k=6)` | Python call |
| RAG Pipeline | LLM Client | `complete_json(system, user, images)` | Python call, then JSON over HTTPS |
| RAG Pipeline | Calculator | `run_steps`, `fill_placeholders`, `drop_unverified`, `render_working` | Python call |
| Indexer | PDF Parser, Chunker, Vector Store | `parse_pdf`, `chunk_document`, `VectorStore.build` then `save` | Python call |

**Evidence:** the source paths in the table above.

## Offline Scripts

No component diagram for Offline Scripts: each script is a short command-line wrapper around the
API Server's components (`build_index.py` calls the Indexer, `inspect_pages.py` the PDF Parser,
`render_figures.py` the figure renderer in `app/figures.py`, `eval/run_eval.py` the RAG Pipeline).
Only `describe_figures.py` has its own logic: it sends each PNG to Gemini's vision model.

No component diagram for the Web Page (one script, `static/app.js`) or for the data stores.
