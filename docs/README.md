# Machine Learning Essentials PDF chatbot: documentation

A FastAPI chatbot that answers questions using only the book *Machine Learning Essentials*, for
evaluators calling `POST /ask` and readers using its web page. Built with Python 3.13, PyMuPDF,
FAISS, local embeddings and an LLM (Gemini, Groq or NVIDIA NIM).

## The five pillars

| # | Pillar | What it answers | Start here |
|---|--------|-----------------|------------|
| 1 | Docs as Code | How these docs are written, reviewed and kept current | [01-docs-as-code](01-docs-as-code/README.md) |
| 2 | arc42 | The whole architecture, in 12 standard sections | [02-arc42](02-arc42/README.md) |
| 3 | C4 model | Architecture diagrams: context → containers → components → code | [03-c4-model](03-c4-model/README.md) |
| 4 | ADR (MADR) | Why each significant technical decision was made | [04-adr](04-adr/README.md) |
| 5 | RTM | Requirement → design → code → test, and the gaps | [05-rtm](05-rtm/README.md) |

## Where to start

| You are… | Read |
|----------|------|
| New to the project | [arc42 §1 Introduction](02-arc42/01-introduction-and-goals.md), then [C4 Level 1](03-c4-model/01-system-context.md) and [Level 2](03-c4-model/02-container.md) |
| About to change the code | [Docs as Code guide](01-docs-as-code/README.md) and [ADR index](04-adr/README.md) |
| Reviewing or testing | [Traceability matrix](05-rtm/README.md) |
| Running or deploying it | [arc42 §7 Deployment view](02-arc42/07-deployment-view.md) |

## Other documentation

- [README.md](../README.md): how to run it, the main choices (tables, figures, maths) and what does not work well yet
- [ARCHITECTURE.md](../ARCHITECTURE.md): one drawing of how the PDF becomes chunks and a question becomes an answer
- [TEST_REPORT.md](../TEST_REPORT.md): the 35 test questions, the results of each run and the mistakes with their reasons
- [AI_USAGE.md](../AI_USAGE.md): how AI tools were used to build the project

## Status

| Generated | Commit | Scope |
|-----------|--------|-------|
| 2026-12-11 | `a0db894` | Whole repository, including the uncommitted changes of 2026-12-11 (PDF pages restored, both contents pages skipped, stricter number check) |
