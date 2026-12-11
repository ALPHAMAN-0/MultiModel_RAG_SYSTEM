# Architecture

Two flows: **indexing** turns the PDF into chunks once, and **answering** turns
each question into an answer with sources.

## 1. How the PDF becomes chunks (indexing)

```
Machine_Learning_Essentials.pdf
        │
        ▼
┌──────────────────────────── app/parser.py (PyMuPDF) ─────────────────────────────┐
│ for every page (skip cover + table of contents):                                 │
│   text blocks with font size / position  ──►  drop running heads, page numbers   │
│   chapter + section titles (by font)     ──►  every block knows its section      │
│   "Definition", "Worked Example", "Key Idea" boxes ──► kept as one block each    │
│   numbered equations (4.1.1)  ──► rebuilt as one line from the fraction-bar      │
│                                   position: sigmoid(z) = 1 / (1 + e^(−z))        │
│   tables   ── app/tables.py ──► find_tables box + repair: wrapped rows merged,   │
│                                 header rows joined, caption "Table X.Y.Z" linked │
│   figures  ── app/figures.py ─► region between caption and the text above,       │
│                                 small text inside kept ("Fit: ŷ = 1.91x + 3.43") │
└──────────────────────────────────────────────────────────────────────────────────┘
        │ blocks (in reading order), 15 tables, 18 figures, 4 equations
        ▼
 scripts/render_figures.py ─► data/figures/figure-7-1-1.png ─► vision model ─►
 data/figure_descriptions.json   (done once, committed; describes every node,
                                  curve, axis, and every tree path as a rule)
        │
        ▼
┌──────────────────────────── app/chunker.py ──────────────────────────────────────┐
│ table   ─► 1 chunk: caption + markdown grid + "row: column = value" lines        │
│ figure  ─► 1 chunk: caption + vision description + text printed in the figure    │
│ text    ─► blocks of one section packed up to ~1200 chars (~250 tokens);         │
│            a block is never split, a new chunk starts at each page break,        │
│            worked examples are always their own chunk                            │
│ every chunk starts with "[Chapter 3 | 3.5 Regularisation | page 14]"             │
│ (the page printed in the book, from the PDF's page labels; PDF page 18)          │
└──────────────────────────────────────────────────────────────────────────────────┘
        │ 162 chunks (125 text, 4 formula, 15 table, 18 figure)
        ▼
┌──────────────────────────── app/store.py ────────────────────────────────────────┐
│ bge-small-en-v1.5 embeddings (local, ONNX)  ─►  FAISS IndexFlatIP (cosine)       │
│ the same chunks in a BM25 keyword index                                          │
│ the 18 figure PNGs ─► jina-clip-v1 image encoder (app/images.py) ─► FAISS        │
│                       (a text-image model: a question can be compared with them) │
└──────────────────────────────────────────────────────────────────────────────────┘
        │
        ▼  index/faiss.index + index/image.index + index/chunks.json + index/meta.json
```

## 2. How a question becomes an answer

```
POST /ask {"question": "Loan tree: income above 40k, debt ratio 0.5. Approve?"}
        │
        ▼  app/schemas.py: strip, reject empty / too long (422)
        │
        ▼  app/store.py  search
   ┌─────────────┐   ┌──────────────┐   ┌────────────────────────┐
   │ FAISS top 30│   │ BM25 top 30  │   │ pictures top 3         │
   │ (text)      │   │ (keywords)   │   │ (jina-clip, weight 0.2)│
   └──────┬──────┘   └──────┬───────┘   └───────────┬────────────┘
          └──────────── RRF ────────────────────────┘
        + "Figure 7.1.1" named in the question? ─► that chunk goes first
        │  top 6 chunks, each with its cosine similarity
        ▼
   best similarity < 0.50 and nothing named? ──yes──► "I don't know..." , sources []
   names only labels the book does not have? ─yes──► "I don't know. The book has no Table 9.9.9."
        │ no                                          (no LLM call)
        ▼  app/prompts.py: rules + passages [S1]..[S6] (+ last turns if session_id)
        │
   a figure in the top 3, within 0.05 of the best similarity (or named)?
        ├─ yes ─► its PNG is attached (max 2) ─► vision model
        │         (Gemini itself, NIM_VISION_MODEL, GROQ_VISION_MODEL)
        │         fails or bad JSON? ─► ask again with text only
        └─ no ──► text model
        ▼  app/llm.py: Gemini, Groq or NVIDIA NIM, temperature 0, JSON reply
   {"answerable": true,
    "answer": "No, reject. Income above 40k → yes → debt ratio above 0.45? 0.5 → yes → Reject (Figure 7.1.1, page 29).",
    "calculation": null,
    "sources": ["S1"]}
        │
        ▼  app/pipeline.py
   answerable = false  ─► answer starts "I don't know", sources = []
   calculation.steps   ─► app/calculator.py evaluates each expression safely
                          (AST whitelist, no eval) and fills {{name}} in the
                          answer, then adds the book's formula and
                          "Working: price = 40 + 2.1 × 70 − 1.5 × 5 = 179.5"
                          (a step that fails → no number, said plainly)
   sources ["S1"]      ─► {"section": "7.1 Decision Trees", "page": 29,
                           "type": "figure", "label": "Figure 7.1.1"}
        │
        ▼
{"answer": "...", "sources": [...]}
```

Errors: no key or the provider fails (after 3 retries on 429/5xx/timeouts) → 503
with the reason. PDF missing or unreadable → the server still starts, `/health`
says why, `/ask` returns 503.

## 3. Files

| File | Job |
|---|---|
| `app/parser.py` | PDF → blocks with page + section, equations, boxes |
| `app/tables.py` | find and repair tables, link caption |
| `app/figures.py` | find figure regions, inner text, render PNG, load descriptions |
| `app/images.py` | jina-clip-v1 picture embeddings, PNG for the vision model |
| `app/text.py` | join lines that LaTeX hyphenated |
| `app/chunker.py` | blocks → chunks |
| `app/store.py` | embeddings, FAISS, BM25, picture search, hybrid search |
| `app/indexing.py` | build / load the index |
| `app/prompts.py` | system prompt and passage formatting |
| `app/llm.py` | Gemini, Groq and NVIDIA NIM clients with retries, pictures for vision models |
| `app/calculator.py` | safe arithmetic + working |
| `app/pipeline.py` | retrieve → gate → pick figure pictures → LLM (text fallback) → calculator → sources |
| `app/main.py` | FastAPI routes, errors, startup |
| `app/streaming.py` | server-sent events for the web page |
| `app/history.py`, `app/metrics.py` | chat history (SQLite), latency/tokens/cost |
| `scripts/` | inspect pages, render and describe figures, build the index |
| `eval/` | 35 test questions and the grader |
