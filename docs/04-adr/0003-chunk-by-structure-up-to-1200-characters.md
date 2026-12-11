---
status: accepted
date: 2026-12-09
decision-makers: project maintainers
---

# Chunk by structure, up to about 1200 characters

## Context and Problem Statement

The parsed book must be cut into chunks for search. The task asks for a chunk size that can be
explained and says a table, a formula or a worked example must never be cut in half. How should
the book be split?

## Decision Drivers

* Never split a table, a formula or a worked example.
* Each chunk should cite exactly one section and page.
* The embedding model (bge-small) reads at most 512 tokens.
* The book is made of short, self-contained units: a definition or worked example is 50–150 words.

## Considered Options

* Structure-aware packing: tables, figures and worked examples are one chunk each; other blocks
  are packed within one section and page up to ~1200 characters
* Fixed-size windows with overlap (for example 500 tokens, 50 overlap) (inferred)
* One chunk per page (inferred)

## Decision Outcome

Chosen option: "Structure-aware packing up to ~1200 characters", because it is the only option
that can never cut a table, formula or worked example, and ~250 tokens holds two to four related
definitions, so a chunk is about one idea and six chunks fit easily in the LLM prompt.

### Consequences

* Good, because each chunk starts with a header "[Chapter | Section | page N]", so it cites one page.
* Good, because a numbered equation is merged into the sentence that introduces it (type `formula`).
* Good, because no overlap is needed: chunks end at natural boundaries.
* Bad, because chunk sizes vary; a long table is one large chunk.

### Confirmation

`tests/test_chunker.py` checks that formulas and worked examples are never split and that every
chunk has a section, a page and a known type. `MAX_CHARS = 1200` in `app/chunker.py`.

## Pros and Cons of the Options

### Fixed-size windows with overlap

* Good, because it needs no knowledge of the document (inferred).
* Bad, because a window boundary can fall inside a table or a worked example.

### One chunk per page

* Good, because citations are trivial (inferred).
* Bad, because a page mixes several topics, which dilutes the embedding (inferred).

## More Information

Backfilled on 2026-12-11 from the code. Evidence: `app/chunker.py`, README "Chunking — and why
~1200 characters". The original reasoning is in the README; points marked (inferred) are
reconstructed. The index holds 160 chunks (123 text, 4 formula, 15 table, 18 figure); two
chunks made from the second contents page were removed on 2026-12-11.
