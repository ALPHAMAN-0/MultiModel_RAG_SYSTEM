# C4 Deployment: where the PDF Chatbot runs

The repository shows three ways to run the chatbot: directly on a machine with Python, with
Docker Compose, and as one Kaggle notebook. No production hosting is configured in the repository.

```mermaid
flowchart TB
    subgraph local ["Developer machine [Deployment node: Python 3.11-3.13 venv]"]
        apiL["<b>API Server</b><br/>[Container: uvicorn app.main:app, port 8000]"]
        scriptsL["<b>Offline Scripts</b><br/>[Container: python -m scripts.*]"]
        filesL[("<b>Search Index, Book PDF, Figure Files,<br/>Chat History DB, Model Cache</b><br/>[Containers: files in the project folder]")]
    end
    subgraph build ["Build machine [Deployment node: docker compose build]"]
        image["<b>Docker image</b><br/>[Artifact: python:3.13-slim]<br/>Code, figure descriptions, both embedding models"]
    end
    subgraph docker ["Docker host [Deployment node: Docker Compose]"]
        apiD["<b>API Server</b><br/>[Container: uvicorn, user appuser, port 8000]"]
        volIndex[("<b>Search Index</b><br/>[Volume: index]")]
        volState[("<b>Chat History DB</b><br/>[Volume: state]")]
        pdfD[("<b>Book PDF</b><br/>[Bind mount, read-only]")]
    end
    subgraph kaggle ["Kaggle [Deployment node: notebook, CPU, internet on]"]
        nb["<b>Kaggle notebook</b><br/>[Container: notebooks/kaggle_test.ipynb]<br/>Writes the project files, tests and runs it"]
    end
    llm["<b>LLM Provider</b><br/>[External System]"]

    apiL -->|"Reads and writes<br/>[files]"| filesL
    scriptsL -->|"Reads and writes<br/>[files]"| filesL
    image -->|"Runs as"| apiD
    apiD -->|"Reads and writes<br/>[FAISS, JSON]"| volIndex
    apiD -->|"Reads and writes<br/>[SQLite]"| volState
    apiD -->|"Reads<br/>[PyMuPDF]"| pdfD
    apiL -->|"Asks<br/>[JSON/HTTPS]"| llm
    apiD -->|"Asks<br/>[JSON/HTTPS]"| llm
    nb -->|"Asks<br/>[JSON/HTTPS]"| llm

    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    classDef c4artifact fill:#ffffff,stroke:#438dd5,color:#000000,stroke-dasharray:3 3
    class apiL,scriptsL,filesL,apiD,volIndex,volState,pdfD,nb c4container
    class image c4artifact
    class llm c4external
    style local fill:none,stroke:#444444
    style build fill:none,stroke:#444444
    style docker fill:none,stroke:#444444
    style kaggle fill:none,stroke:#444444
```

Legend: blue boxes are containers, the dashed white box is a built artifact, grey is external.

## Elements

| Element | Type | Technology | Responsibility |
|---------|------|------------|----------------|
| Developer machine | Deployment node | Python 3.11–3.13 virtual environment | `pip install -r requirements.txt`, `python -m scripts.build_index`, `uvicorn app.main:app --port 8000` |
| Build machine | Deployment node | `docker compose up --build` | Builds the image and downloads both embedding models into it, so the container needs internet only for the LLM |
| Docker image | Artifact | `python:3.13-slim`, non-root user `appuser`, health check on `/health` | Code, `static/`, `scripts/`, `data/figure_descriptions.json`, models in `/app/models` |
| Docker host | Deployment node | Docker Compose service `chatbot` | Runs the image; `.env` as `env_file`; volumes `index` and `state`; the PDF mounted read-only; `restart: unless-stopped` |
| Kaggle | Deployment node | Kaggle notebook (CPU) | `notebooks/kaggle_test.ipynb` writes every project file, runs the unit tests, builds the index and asks example questions; the key comes from Kaggle Secrets |

## Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| Docker image | API Server (Docker host) | Started with `uvicorn app.main:app --host 0.0.0.0 --port 8000` | Docker |
| API Server (Docker host) | Search Index volume | Built on first start (about a minute), then loaded | FAISS, JSON |
| API Server (Docker host) | Chat History DB volume | `HISTORY_DB=/app/state/history.db` | SQLite |
| API Server (any node) | LLM Provider | Key from `GEMINI_API_KEY`, `GROQ_API_KEY` or `NVIDIA_API_KEY` | JSON over HTTPS |

Figure PNGs are not in git or in a volume: the server renders them again from the PDF at startup
when they are missing.

**Evidence:** `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `README.md` ("How to run"),
`scripts/make_kaggle_notebook.py`, `notebooks/kaggle_test.ipynb`, `app/indexing.py`
