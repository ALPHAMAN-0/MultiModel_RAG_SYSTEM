# 3. Context and Scope

Who and what the PDF Chatbot talks to, and where its responsibility ends.

Diagram: [C4 Level 1: System Context](../03-c4-model/01-system-context.md)

## Business context

| Actor / partner | What it sends to the system | What it gets back |
|-----------------|-----------------------------|-------------------|
| Evaluator | A question as `{"question": "..."}` | `{"answer": "...", "sources": [...]}`; "I don't know" with `sources: []` when the book has no answer |
| Reader | Questions and follow-ups in the web page | The answer streamed in pieces, the sources, the matching table or figure, the calculation working |
| Maintainer | Commands: build the index, render and describe figures, inspect pages, evaluate | Index files, figure PNGs and descriptions, test and evaluation reports |
| LLM Provider | The JSON answer, token counts | The system rules, the numbered passages, the question and up to 2 figure pictures |
| Model Hub | The embedding model files | Download requests (inferred) |

## Technical context

| Interface | Protocol / format | Channel |
|-----------|-------------------|---------|
| `POST /ask`, `POST /chat` | JSON over HTTP | API Server, port 8000 |
| `POST /ask/stream` | Server-sent events over HTTP | API Server |
| `GET`/`DELETE /history/{session_id}`, `GET /health`, `GET /metrics` | JSON over HTTP | API Server |
| `GET /`, `/static/*`, `/figures/*.png` | HTML, JS, CSS, PNG over HTTP | API Server (static files) |
| Gemini API | JSON over HTTPS, key in `GEMINI_API_KEY` | `app/llm.py` (`GeminiClient`) |
| Groq API | OpenAI-style JSON over HTTPS, key in `GROQ_API_KEY` | `app/llm.py` (`GroqClient`) |
| NVIDIA NIM | OpenAI-style JSON over HTTPS, key in `NVIDIA_API_KEY`, base URL in `NIM_BASE_URL` | `app/llm.py` (`NIMClient`) |
| Model download | HTTPS through fastembed (inferred) | `app/store.py`, `app/images.py`, `Dockerfile` |

## Scope

Inside the system: reading the PDF, chunking, indexing, search, prompting, calling the LLM,
Python arithmetic, checking numbers and sources, the API, the web page, chat history, metrics,
the evaluation and the build scripts.

Outside the system: the language model itself (an external API), hosting the embedding models,
OCR of scanned PDFs (not supported), other books (the parser is tuned to this one), user accounts
and authentication (not done), and online hosting (not configured in the repository).

**Evidence:** `app/main.py`, `app/llm.py`, `app/config.py`, `static/app.js`, `README.md`
