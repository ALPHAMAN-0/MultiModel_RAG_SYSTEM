# C4 Level 2: Containers, PDF Chatbot

The PDF Chatbot zoomed in: one Python server process, a static web page, a set of offline
scripts and the files they share. For technical readers who want to know what runs where and
which files hold what.

```mermaid
flowchart TB
    reader(["<b>Reader</b><br/>[Person]"])
    evaluator(["<b>Evaluator</b><br/>[Person]"])
    maintainer(["<b>Maintainer</b><br/>[Person]"])
    subgraph boundary ["PDF Chatbot [Software System]"]
        web["<b>Web Page</b><br/>[Container: HTML, CSS, JavaScript]<br/>Chat UI: streams the answer, shows tables and figures"]
        api["<b>API Server</b><br/>[Container: FastAPI on Uvicorn, Python 3.13]<br/>Search, LLM call, Python arithmetic, sources"]
        scripts["<b>Offline Scripts</b><br/>[Container: Python command line]<br/>Build the index, render and describe figures, evaluate"]
        index[("<b>Search Index</b><br/>[Container: FAISS files + JSON in index/]<br/>Chunks, text vectors, picture vectors, metadata")]
        pdf[("<b>Book PDF</b><br/>[Container: PDF file in data/]<br/>Machine_Learning_Essentials.pdf, not in git")]
        figs[("<b>Figure Files</b><br/>[Container: PNG + JSON in data/]<br/>18 figure pictures and their descriptions")]
        history[("<b>Chat History DB</b><br/>[Container: SQLite]<br/>Questions, answers and sources per session")]
        models[("<b>Model Cache</b><br/>[Container: ONNX files in models/]<br/>bge-small and jina-clip-v1")]
    end
    llm["<b>LLM Provider</b><br/>[External System]"]
    hub["<b>Model Hub</b><br/>[External System]"]

    reader -->|"Uses<br/>[HTTP]"| web
    web -->|"POST /ask/stream, GET and DELETE /history,<br/>GET /health, /metrics, /figures<br/>[JSON, server-sent events]"| api
    evaluator -->|"POST /ask<br/>[JSON/HTTP]"| api
    maintainer -->|"Runs<br/>[command line]"| scripts
    api -->|"Loads, or builds if missing<br/>[FAISS, JSON]"| index
    api -->|"Reads to build the index<br/>[PyMuPDF]"| pdf
    api -->|"Reads descriptions, serves PNGs,<br/>renders missing ones<br/>[files]"| figs
    api -->|"Reads and writes turns<br/>[SQLite]"| history
    api -->|"Loads embedding models<br/>[fastembed, ONNX]"| models
    api -->|"Asks for a JSON answer<br/>[JSON/HTTPS]"| llm
    scripts -->|"Writes<br/>[FAISS, JSON]"| index
    scripts -->|"Reads<br/>[PyMuPDF]"| pdf
    scripts -->|"Writes PNGs and descriptions<br/>[files]"| figs
    scripts -->|"Describes figures, answers test questions<br/>[JSON/HTTPS]"| llm
    models -.->|"Filled on first use<br/>[HTTPS] (inferred)"| hub

    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class reader,evaluator,maintainer c4person
    class web,api,scripts,index,pdf,figs,history,models c4container
    class llm,hub c4external
    style boundary fill:none,stroke:#444444,stroke-dasharray:5 5
```

## Elements

| Element | Type | Technology | Responsibility |
|---------|------|------------|----------------|
| Web Page | Container | Plain HTML, CSS and JavaScript in `static/`, no build step | Sends the question, shows the stages, the answer, the sources and the matching table or figure |
| API Server | Container | FastAPI 0.165, Uvicorn, Pydantic 2, Python 3.13 | Endpoints `/ask`, `/chat`, `/ask/stream`, `/history`, `/health`, `/metrics`; runs the whole answer pipeline |
| Offline Scripts | Container | Python modules run with `python -m` | `scripts/build_index.py`, `render_figures.py`, `describe_figures.py`, `inspect_pages.py`, `make_kaggle_notebook.py`, and `eval/run_eval.py` |
| Search Index | Container (data store) | FAISS `IndexFlatIP` files, `chunks.json`, `meta.json` in `index/` | The 160 chunks, their bge-small vectors, the 18 figure picture vectors and the index format and models used |
| Book PDF | Container (data store) | PDF in `data/` | The only source of answers; not committed |
| Figure Files | Container (data store) | PNGs in `data/figures/` (not committed), `data/figure_descriptions.json` (committed) | Figure pictures for the vision model and the web page; text descriptions for search |
| Chat History DB | Container (data store) | SQLite file `history.db` | One row per question and answer, used for follow-up questions |
| Model Cache | Container (data store) | fastembed ONNX models in `models/` | Text embeddings (bge-small) and text-image embeddings (jina-clip-v1) |
| LLM Provider | External System | Gemini, Groq or NVIDIA NIM | See [Level 1](01-system-context.md) |
| Model Hub | External System | Hugging Face (inferred) | See [Level 1](01-system-context.md) |

## Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| Reader | Web Page | Opens `GET /` and asks questions | HTTP |
| Web Page | API Server | Streams answers, reads and clears history, checks health and metrics, loads figure PNGs | JSON, server-sent events over HTTP |
| Evaluator | API Server | `POST /ask` with `{"question"}` | JSON over HTTP |
| API Server | Search Index | Loads it at startup; builds it (about a minute) when it is missing or from an older format | FAISS, JSON |
| API Server | Book PDF | Parses it when the index must be built | PyMuPDF |
| API Server | Figure Files | Reads the descriptions, serves `/figures/*.png`, renders missing PNGs at startup | Files |
| API Server | Chat History DB | Stores each turn; reads the last turns of a session | SQLite |
| API Server | Model Cache | Loads the embedding models | fastembed (ONNX Runtime) |
| API Server | LLM Provider | Sends the prompt, the passages and up to 2 figure PNGs; retries 429, 5xx and timeouts | JSON over HTTPS |
| Offline Scripts | Search Index, Figure Files | Build the index; render PNGs; write `figure_descriptions.json` | FAISS, JSON, PNG |
| Offline Scripts | LLM Provider | `describe_figures.py` uses Gemini vision; `run_eval.py` runs the pipeline | JSON over HTTPS |
| Model Cache | Model Hub | fastembed downloads a model that is not cached | HTTPS (inferred) |

**Evidence:** `app/main.py`, `app/indexing.py`, `app/store.py`, `app/history.py`, `app/config.py`,
`static/app.js`, `scripts/`, `eval/run_eval.py`, `Dockerfile`, `docker-compose.yml`, `.gitignore`
