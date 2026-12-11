---
status: accepted
date: 2026-12-11
decision-makers: project maintainers
---

# Figures: committed text descriptions, picture search and vision answers

## Context and Problem Statement

The book's 18 figures are vector drawings, not image files, and some facts appear only inside a
figure (the loan tree's rules, "AUC=0.95", "Fit: ŷ = 1.91x + 3.43"). The task asks to make figures
searchable as text and allows committing saved descriptions so the tool runs without a vision
model. How should figures be found and read?

## Decision Drivers

* Some answers exist only in a drawing.
* The chatbot must run without a vision model (task: saved descriptions may be committed).
* A vision failure must never cost the answer.
* Text-only LLMs (Groq, the NIM text model) must still answer figure questions.

## Considered Options

* Text only: caption + vision-model description + text printed inside the figure, committed in
  `data/figure_descriptions.json`
* Text plus pictures: the same text, plus picture search with jina-clip-v1 and sending the figure
  PNG to a vision LLM, with a fallback to text
* Pictures only: no descriptions, a vision LLM reads every figure at question time (inferred)

## Decision Outcome

Chosen option: "Text plus pictures", because the text descriptions make figures findable by the
much stronger text search and work with text-only models, while the pictures let a vision model
read the drawing itself when a figure is one of the best passages.

### Consequences

* Good, because figures are searchable without any vision model; descriptions are in git.
* Good, because picture search at weight 0.2 puts the figure first for all 7 figure test
  questions (5/7 without it) and changes no other retrieval number (TEST_REPORT.md).
* Good, because at most 2 pictures are sent, only for a figure in the top 3 within 0.05 of the
  best similarity, or named in the question.
* Good, because a failed picture request is asked again with text only.
* Bad, because jina-clip-v1 adds about 0.9 GB to download and about 1 GB of memory
  (`IMAGE_EMBED_MODEL=none` switches it off).
* Bad, because the vision answers were not measured on the live API: on 2026-12-11 the hosted NIM
  vision requests returned 503, so the evaluation measured the text fallback.

### Confirmation

`tests/test_multimodal.py` covers picture search, which pictures are sent, the request format per
provider and the fallback to text. `data/figure_descriptions.json` holds 18 descriptions.

## Pros and Cons of the Options

### Text only

* Good, because it is simple and runs anywhere.
* Bad, because a description can miss or misread a detail of the drawing, and nothing checks it
  against the picture at answer time.

### Pictures only

* Good, because nothing has to be described in advance (inferred).
* Bad, because every figure question would need a vision model, and figures would not be
  findable by text search (inferred).

## More Information

Backfilled on 2026-12-11 from the code. Evidence: `app/figures.py`, `app/images.py`,
`app/pipeline.py` (`select_images`, `_ask_llm`), `scripts/render_figures.py`,
`scripts/describe_figures.py`, README "Figures" and "Multimodal". The descriptions were written by
a vision model looking at the rendered PNGs (see AI_USAGE.md). The text-only part dates from
2026-12-09; picture search and vision answers were added on 2026-12-11.
