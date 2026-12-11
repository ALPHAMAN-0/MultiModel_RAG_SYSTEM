# C4 Level 1: System Context, PDF Chatbot

The PDF Chatbot answers questions using only the book *Machine Learning Essentials* (48 pages).
This diagram shows who uses it and which outside systems it depends on.

```mermaid
flowchart TB
    reader(["<b>Reader</b><br/>[Person]<br/>Asks questions about the book in the browser"])
    evaluator(["<b>Evaluator</b><br/>[Person]<br/>Sends test questions to POST /ask, for example the hiring team"])
    maintainer(["<b>Maintainer</b><br/>[Person]<br/>Builds the index, describes figures, runs the tests and evaluation"])
    bot["<b>PDF Chatbot</b><br/>[Software System]<br/>Answers from the book with sources, Python arithmetic and I don't know"]
    llm["<b>LLM Provider</b><br/>[External System: Gemini, Groq or NVIDIA NIM API]<br/>Writes the answer as JSON; reads figure pictures"]
    hub["<b>Model Hub</b><br/>[External System: Hugging Face (inferred)]<br/>Hosts the embedding models"]

    reader -->|"Asks questions using<br/>[HTTP, web page]"| bot
    evaluator -->|"Sends questions using<br/>[JSON/HTTP]"| bot
    maintainer -->|"Runs scripts using<br/>[command line]"| bot
    bot -->|"Asks for an answer using<br/>[JSON/HTTPS]"| llm
    bot -->|"Downloads models on first use using<br/>[HTTPS] (inferred)"| hub

    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef c4system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class reader,evaluator,maintainer c4person
    class bot c4system
    class llm,hub c4external
```

## Elements

| Element | Type | Technology | Responsibility |
|---------|------|------------|----------------|
| Reader | Person | Web browser | Asks questions and follow-ups, sees the answer with its table or figure |
| Evaluator | Person | Any HTTP client | Sends `{"question": ...}` to `POST /ask` and checks `answer` and `sources` |
| Maintainer | Person | Command line | Builds the index, renders and describes figures, runs `pytest` and the evaluation |
| PDF Chatbot | Software System | Python 3.13, FastAPI | Answers only from the book, cites section, PDF page and label, computes in Python |
| LLM Provider | External System | Gemini (default), Groq or NVIDIA NIM REST APIs | Returns the answer as JSON at temperature 0; a vision model reads figure PNGs |
| Model Hub | External System | Hugging Face (inferred from the model cache layout) | Serves `BAAI/bge-small-en-v1.5` and `jinaai/jina-clip-v1` to fastembed |

## Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| Reader | PDF Chatbot | Asks questions in the web page | HTTP, server-sent events |
| Evaluator | PDF Chatbot | Sends questions, gets `{"answer", "sources"}` | JSON over HTTP |
| Maintainer | PDF Chatbot | Runs `scripts/` and `eval/` | Command line |
| PDF Chatbot | LLM Provider | Sends the question and 6 passages (and up to 2 figure pictures) | JSON over HTTPS, key from an environment variable |
| PDF Chatbot | Model Hub | Downloads the embedding models once; the Docker image has them built in | HTTPS (inferred) |

**Evidence:** `app/llm.py`, `app/config.py`, `.env.example`, `app/store.py`, `app/images.py`,
`Dockerfile`, `README.md`
