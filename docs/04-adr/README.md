# Architecture Decision Records

This folder records the significant technical decisions of the Machine Learning Essentials PDF
chatbot in the [MADR](https://adr.github.io/madr/) format: one file per decision, numbered, never
deleted.

| ADR | Title | Status | Date |
|-----|-------|--------|------|
| [0001](0001-use-markdown-architectural-decision-records.md) | Use Markdown Architectural Decision Records | accepted | 2026-12-11 |
| [0002](0002-parse-the-pdf-by-layout-with-pymupdf.md) | Parse the PDF by layout with PyMuPDF | accepted | 2026-12-09 |
| [0003](0003-chunk-by-structure-up-to-1200-characters.md) | Chunk by structure, up to about 1200 characters | accepted | 2026-12-09 |
| [0004](0004-hybrid-local-retrieval-with-faiss-and-bm25.md) | Hybrid local retrieval: bge-small embeddings in FAISS, BM25 and rank fusion | accepted | 2026-12-09 |
| [0005](0005-figures-as-descriptions-pictures-and-vision-answers.md) | Figures: committed text descriptions, picture search and vision answers | accepted | 2026-12-11 |
| [0006](0006-do-arithmetic-in-python-from-llm-written-steps.md) | Do the arithmetic in Python from steps the LLM writes | accepted | 2026-12-11 |
| [0007](0007-say-i-dont-know-in-three-layers.md) | Say "I don't know" in three layers | accepted | 2026-12-09 |

## Adding a decision

1. Copy [template.md](template.md) to the next free number: `NNNN-short-title.md`.
2. Fill it in with `status: proposed` and open a pull request with the code change.
3. Set `status: accepted` when the pull request is merged, and add a row to this table and to
   [arc42 §9](../02-arc42/09-architecture-decisions.md).
4. To change an accepted decision, write a new ADR and set the old one to
   `superseded by ADR-NNNN`. Do not edit the old ADR's content.
