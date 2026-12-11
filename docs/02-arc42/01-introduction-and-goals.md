# 1. Introduction and Goals

What the PDF Chatbot does, the qualities that matter most, and who cares about it.

## Requirements overview

The PDF Chatbot answers questions using only the 48-page textbook *Machine Learning Essentials*
(9 chapters and an appendix). It was built as a home task for an AI Software Engineer internship,
which asks for a Python and FastAPI chatbot that handles the book's text, tables, figures and
formulas. Key features:

* Reads the whole PDF: text, 15 tables (rows and columns kept together), 18 figures and 4 numbered
  equations, each linked to its number, caption, section and PDF page.
* Makes figures searchable through committed vision-model descriptions, and searches the figure
  pictures themselves.
* Finds the best 6 chunks with local embeddings in FAISS, BM25 and picture search.
* Answers only from those chunks with an LLM (Gemini, Groq or NVIDIA NIM) and cites the section,
  PDF page, type and label.
* Does the arithmetic of calculation questions in Python and shows the working.
* Says "I don't know" with empty sources when the book has no answer, and corrects false premises.
* `POST /ask` in the exact required format, plus a web page, streaming, chat history, metrics and
  Docker.

The full list with IDs is in the [RTM](../05-rtm/README.md).

## Quality goals

| Priority | Quality goal | Motivation |
|----------|--------------|------------|
| 1 | Functional suitability: correct answers only from the book | The task's main test: tables, figures, calculations and "I don't know" (FR-06, FR-07, FR-09 in the [RTM](../05-rtm/README.md#functional-requirements)); measured with 35 questions in `TEST_REPORT.md` |
| 2 | Reliability | An LLM outage, a vision failure or a missing PDF must give a clear error or a text-only answer, never a crash: NFR-03, NFR-06 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| 3 | Security | The LLM key stays out of git, and LLM-written expressions are evaluated without code execution: NFR-01, NFR-04, NFR-05 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| 4 | Portability | The evaluators must be able to run it: local embeddings, committed figure descriptions, Docker with the models built in, a Kaggle notebook: NFR-02 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| 5 | Maintainability | Tests run without a key and without the PDF; code is explained in module docstrings: NFR-07 ([RTM](../05-rtm/README.md#non-functional-requirements)) |

## Stakeholders

| Role | Expectation |
|------|-------------|
| Evaluator (hiring team) | Sends its own questions to `POST /ask` in the required format; expects correct answers, sources and honest "I don't know" |
| Reader | Asks questions in the web page and sees the matching table or figure next to the answer |
| Maintainer (the applicant) | Understands, runs, tests and explains the system; documents AI use honestly |

**Evidence:** `README.md`, `app/schemas.py`, `TEST_REPORT.md`, `AI_USAGE.md`
