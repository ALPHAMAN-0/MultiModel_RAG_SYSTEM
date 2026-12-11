# 6. Runtime View

How the building blocks work together in the scenarios that matter most.

## Answering a calculation question

The Evaluator asks "House-price model: 70 m², 5 years old. Price?". The LLM picks the book's
model and writes the steps; Python computes 179.5 and the answer cites Section 3.2, PDF page 16.

```mermaid
sequenceDiagram
    actor Evaluator
    participant API as HTTP API
    participant Pipe as RAG Pipeline
    participant Store as Vector Store
    participant Prompt as Prompt Builder
    participant LLMC as LLM Client
    participant LLM as LLM Provider
    participant Calc as Calculator
    Evaluator->>API: POST /ask with the question as JSON
    API->>API: validate (empty or too long gives 422)
    API->>Pipe: ask(question)
    Pipe->>Store: search(question, k=6)
    Store-->>Pipe: 6 hits (dense + BM25 + picture, fused)
    Pipe->>Pipe: gate: best similarity at least 0.50, no missing label
    Pipe->>Prompt: build_user_prompt(question, hits)
    Pipe->>LLMC: complete_json(system rules, passages)
    LLMC->>LLM: POST (JSON, temperature 0)
    LLM-->>LLMC: JSON with answer text using {{price}}, the calculation steps, sources S2
    LLMC-->>Pipe: LLMResponse
    Pipe->>Calc: run_steps(steps)
    Calc-->>Pipe: price = 40 + 2.1 × 70 − 1.5 × 5 = 179.5
    Pipe->>Calc: drop sentences with numbers that are not inputs or the result, fill {{price}}
    Pipe->>Pipe: add the working, map S2 to its section, PDF page, type, label
    Pipe-->>API: AnswerResult
    API-->>Evaluator: JSON answer and sources, section 3.2, page 16
```

* Only numbers, operators, earlier step names and a few maths functions are evaluated; `eval` is
  never used (`app/calculator.py`).
* If a step fails, the answer gives no number and says so (`_calculation_failed` in `app/pipeline.py`).
* If the LLM cites no valid passage, the sources are the table or figure the answer names, or the
  page it names (`_sources_named_in` in `app/pipeline.py`).

## Saying "I don't know"

Three exits, two of them without an LLM call.

```mermaid
sequenceDiagram
    actor Evaluator
    participant API as HTTP API
    participant Pipe as RAG Pipeline
    participant Store as Vector Store
    participant LLM as LLM Provider
    Evaluator->>API: POST /ask
    API->>Pipe: ask(question)
    Pipe->>Store: search, and labels the book does not have
    alt question names only labels the book lacks (Table 9.9.9)
        Pipe-->>API: I don't know. The book has no Table 9.9.9.
    else best similarity below 0.50 and no label named
        Pipe-->>API: I don't know. The book does not cover this question.
    else otherwise
        Pipe->>LLM: passages and question
        LLM-->>Pipe: JSON with answerable false
        Pipe->>Pipe: force the answer to start with I don't know
        Pipe-->>API: answer, sources = []
    end
    API-->>Evaluator: answer starting with I don't know, empty sources
```

* The gate threshold is `MIN_SIMILARITY` (default 0.50), tuned on the test questions (`app/config.py`).
* An "I don't know" answer never has sources (`generate` in `app/pipeline.py`).

## Answering with a figure picture

When a figure is among the best passages, its PNG goes to a vision model; if that request fails,
the question is asked again with text only.

```mermaid
sequenceDiagram
    actor Reader
    participant Web as Web Page
    participant API as HTTP API
    participant Pipe as RAG Pipeline
    participant LLMC as LLM Client
    participant LLM as LLM Provider
    Reader->>Web: Loan tree: income above 40k, debt ratio 0.5. Approve?
    Web->>API: POST /ask/stream
    API->>Pipe: retrieve
    API-->>Web: event retrieved (passages)
    Pipe->>Pipe: select_images: Figure 7.1.1 is in the top 3 and within 0.05 of the best
    Pipe->>LLMC: complete_json(rules, passages, [figure-7-1-1.png])
    LLMC->>LLM: vision model request
    alt the picture request works
        LLM-->>LLMC: JSON answer
    else 503, timeout or broken JSON
        LLMC-->>Pipe: LLMError
        Pipe->>LLMC: complete_json(rules, passages), text only
        LLMC->>LLM: text model request
        LLM-->>LLMC: JSON answer
    end
    Pipe-->>API: AnswerResult (images_read)
    API-->>Web: answer pieces, then the sources and the figure
```

* At most `MAX_IMAGES` pictures (default 2) are sent (`select_images` in `app/pipeline.py`).
* A failed picture request is retried once, not three times (`app/llm.py`).

## Starting the server

```mermaid
sequenceDiagram
    participant Uvicorn
    participant API as HTTP API
    participant Idx as Indexer
    participant Store as Vector Store
    participant Parser as PDF Parser
    Uvicorn->>API: lifespan start
    API->>Idx: load_or_build(settings) in a worker thread
    Idx->>Store: load index (check format and models)
    alt index loads
        Store-->>Idx: VectorStore
        Idx->>Idx: render missing figure PNGs
    else missing, older format or other models
        Idx->>Parser: parse_pdf (PDFReadError if missing or unreadable)
        Idx->>Store: build and save (about a minute)
    end
    alt PDF unreadable or index broken
        API->>API: pipeline = None, problem = reason
        Note over API: /health says degraded, /ask returns 503 with the reason
    else no LLM key
        API->>API: pipeline without LLM
        Note over API: off-topic questions still get I don't know, others get 503
    end
```

**Evidence:** `app/main.py`, `app/pipeline.py`, `app/calculator.py`, `app/indexing.py`,
`app/store.py`, `app/llm.py`, `app/streaming.py`
