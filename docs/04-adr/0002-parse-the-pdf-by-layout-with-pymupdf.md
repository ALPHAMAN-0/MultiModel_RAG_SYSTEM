---
status: accepted
date: 2026-12-09
decision-makers: project maintainers
---

# Parse the PDF by layout with PyMuPDF

## Context and Problem Statement

The book has text, 15 tables, 18 figures and numbered formulas, and the chatbot must cite the
section and PDF page of each one. Plain text extraction mixes them up: table cells come out one
per line, labels printed inside figures land in the middle of paragraphs, and fractions are split
over lines. How should the PDF be read so that each table, figure and formula stays whole and
knows its number, caption, section and page?

## Decision Drivers

* Keep every table's rows and columns together (a task requirement).
* Link every table and figure to its number, caption, section and page.
* Figures are vector drawings, not embedded images, so there is nothing to "extract".
* Runs locally, without a paid service.

## Considered Options

* PyMuPDF text blocks with font size and position, plus repair rules for this book's layout
* Plain text extraction (one string per page)
* A generic document loader (LangChain or Unstructured) (inferred)

## Decision Outcome

Chosen option: "PyMuPDF text blocks with font size and position", because the font size and
position tell body text (~10 pt), section titles (~14 pt), chapter titles (> 20 pt) and text
inside figures (≤ 9 pt) apart, which plain text cannot.

### Consequences

* Good, because every block knows its PDF page and section, so citations are exact.
* Good, because `find_tables` finds all 15 table boxes and `app/tables.py` repairs wrapped rows
  and split headers, so each table becomes one chunk with a markdown grid and one line per row.
* Good, because a figure is found as the area between its caption and the body text above it,
  and the small text inside it ("Fit: ŷ = 1.91x + 3.43") is kept.
* Bad, because the thresholds and rules are tuned to this LaTeX book; another PDF needs checking
  with `scripts/inspect_pages.py`.
* Bad, because scanned PDFs (no text layer) are rejected; there is no OCR.

### Confirmation

`tests/test_chunker.py` checks on the real PDF that 15 tables, 18 figures and 4 equations are
found, that labels link to the right section and page, that table rows stay together and that
both contents pages are skipped.

## Pros and Cons of the Options

### Plain text extraction

* Good, because it is one call per page.
* Bad, because table cells, figure labels and fraction parts are mixed into the text
  (seen with `scripts/inspect_pages.py`, README "Reading the PDF").

### A generic document loader

* Good, because it works on many document types without custom rules (inferred).
* Bad, because it would still need this book's caption, float and table-repair rules to meet
  the citation requirement (inferred).

## More Information

Backfilled on 2026-12-11 from the code. Evidence: `app/parser.py`, `app/tables.py`,
`app/figures.py`, `app/text.py`, README "Reading the PDF". The original reasoning was not
recorded beyond the README; points marked (inferred) are reconstructed.
