---
status: accepted
date: 2026-12-09
decision-makers: project maintainers
---

# Hybrid local retrieval: bge-small embeddings in FAISS, BM25 and rank fusion

## Context and Problem Statement

For each question the chatbot must find the best chunks of the book (about 160 chunks). Questions
use both meaning ("which methods are slow on big data") and exact names ("lasso", "k-NN",
"Table 3.5.1"). Which embedding model, vector store and ranking should be used?

## Decision Drivers

* Runs locally, with no API key and no GPU.
* Exact names and table numbers must match exactly.
* A table, figure or equation named in the question should come first.
* The similarity to the question must be usable for an "I don't know" gate
  ([ADR-0007](0007-say-i-dont-know-in-three-layers.md)).

## Considered Options

* Local `BAAI/bge-small-en-v1.5` (fastembed, ONNX) in a FAISS `IndexFlatIP`, plus BM25, merged
  with reciprocal rank fusion (RRF)
* Dense search only
* A hosted embedding API with a hosted vector database (inferred)

## Decision Outcome

Chosen option: "Local bge-small in FAISS plus BM25, merged with RRF", because it needs no key,
runs on the CPU without PyTorch, and BM25 catches the exact terms that an embedding can blur.

### Consequences

* Good, because an exact (flat) index over ~160 vectors answers in microseconds; approximate
  indexes only pay off at hundreds of thousands of vectors.
* Good, because RRF needs no calibration between cosine and BM25 scores.
* Good, because a label named in the question ("Figure 7.1.1") is put first.
* Good, because the right page is in the top 6 for all 28 answerable test questions
  ([TEST_REPORT.md](../../TEST_REPORT.md)).
* Bad, because exercises and summaries repeat a section's key words and can outrank the passage
  with the answer (TEST_REPORT.md, mistake 4).
* Bad, because the first start downloads the embedding model (the Docker image bakes it in).

### Confirmation

`requirements.txt` pins `fastembed`, `faiss-cpu` and `rank-bm25`; all search goes through
`VectorStore.search` in `app/store.py`. `python -m eval.run_eval --retrieval-only` reports how many
questions have the expected page in the top 6.

## Pros and Cons of the Options

### Dense search only

* Good, because it is simpler.
* Bad, because exact names and numbers like "Table 3.5.1" are matched only loosely (README "Search").

### A hosted embedding API with a hosted vector database

* Good, because nothing large is downloaded (inferred).
* Bad, because it needs another key and network access for every question (inferred).

## More Information

Backfilled on 2026-12-11 from the code. Evidence: `app/store.py`, `app/indexing.py`,
`requirements.txt`, README "Search". The original reasoning is in the README; points marked
(inferred) are reconstructed. The picture ranking added on 2026-12-11 is a third list in the same
fusion, see [ADR-0005](0005-figures-as-descriptions-pictures-and-vision-answers.md).
