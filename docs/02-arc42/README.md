# arc42 architecture documentation

The PDF Chatbot answers questions using only the book *Machine Learning Essentials*. It is one
Python process (FastAPI) that reads the PDF by layout, cuts it into chunks that never split a
table, formula or worked example, finds the best chunks with local embeddings, BM25 and picture
search, asks an LLM to answer only from them, does any arithmetic in Python, and returns the
answer with its section and PDF page. A static web page, offline scripts and file-based stores
complete it.

| § | Section | Summary |
|---|---------|---------|
| 1 | [Introduction and Goals](01-introduction-and-goals.md) | A book-only chatbot for an internship task; goals: correct grounded answers, reliability, security, portability |
| 2 | [Architecture Constraints](02-architecture-constraints.md) | Python and FastAPI, the required `/ask` format with PDF pages, the PDF not in git, free LLM plans, CPU only |
| 3 | [Context and Scope](03-context-and-scope.md) | Evaluator, Reader and Maintainer; the LLM Provider and Model Hub; the HTTP endpoints |
| 4 | [Solution Strategy](04-solution-strategy.md) | Layout parsing, structure chunks, hybrid local search, figures as text and pictures, Python arithmetic, three-layer "I don't know" |
| 5 | [Building Block View](05-building-block-view.md) | API Server, Web Page, Offline Scripts, data stores; the 14 modules of `app/` |
| 6 | [Runtime View](06-runtime-view.md) | A calculation answer, "I don't know", a figure picture with text fallback, server start |
| 7 | [Deployment View](07-deployment-view.md) | Local, Docker Compose and Kaggle; every environment variable |
| 8 | [Crosscutting Concepts](08-crosscutting-concepts.md) | Grounding, file persistence, validation, error handling, configuration, logging, tests |
| 9 | [Architecture Decisions](09-architecture-decisions.md) | Seven ADRs |
| 10 | [Quality Requirements](10-quality-requirements.md) | Eleven quality scenarios with their measures |
| 11 | [Risks and Technical Debt](11-risks-and-technical-debt.md) | LLM-dependent calculations, no auth, untested live vision, book-specific parser, no CI |
| 12 | [Glossary](12-glossary.md) | Terms such as chunk, gate, placeholder, RRF |

## Quick tour

For a 10-minute overview read §1, §3, §4 and §5.

**Evidence:** `app/`, `README.md`, `ARCHITECTURE.md`
