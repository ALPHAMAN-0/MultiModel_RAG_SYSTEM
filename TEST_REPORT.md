# Test report

## What is tested

`eval/questions.json` has **35 questions**, 7 in each required category:

| Category | Questions | What they check |
|---|---|---|
| text | T1–T7 | definitions and explanations; T6 and T7 have a **false premise** ("Why do neural networks have convex objectives?", "Why does lasso keep every feature with a small non-zero weight?") that must be corrected |
| table | TB1–TB7 | facts that are only in a table (Tables A.1.1, 3.5.1, 7.2.1, 8.2.1, 5.5.1, 6.1.1, 1.2.1) |
| figure | F1–F7 | facts that are only in a drawing: the loan tree, ROC curve, fitted line, network size, learning-rate paths, impurity curves |
| calculation | C1–C7 | house price, Bayes, precision/recall, sigmoid, gradient-descent step, odds factor, F1 |
| not in book | N1–N7 | one off-topic question and six **machine-learning questions the book does not answer** (Adam's default learning rate, dropout rate, silhouette formula, ...) |

The four examples from the task are included: TB1 (k-NN and kernel SVM), F1 (reject the loan),
C1 ($179,500) and TB2 (no, only lasso).

Each question has the expected answer, the expected page(s) and label, words that must appear
(with alternatives, e.g. `["179.5", "179,500"]`) and words that must not appear.
`eval/run_eval.py` grades three things:

* **answer correct**: all required words present, no forbidden words; for "not in book" questions
  the answer must start with "I don't know" and `sources` must be empty;
* **source correct**: a cited page is one of the expected pages;
* **retrieval correct**: an expected page is among the 6 chunks sent to the LLM.

Run it with `python -m eval.run_eval` (writes `eval/results.json` and `eval/results.md`) or
`python -m eval.run_eval --retrieval-only` (no LLM key needed).

There are also **76 unit and API tests** (`pytest`), which do not need a key: the required JSON
format, empty / too long / wrong-type questions (422), LLM errors and bad LLM replies (503),
a missing or unreadable PDF, unexpected errors (JSON 500, or an `error` event in the stream),
the calculator (including attempts to make it hang), the chunker on the real PDF (15 tables,
18 figures, 4 equations, 10 worked examples, none of them split) and chat history.

## Results

### Retrieval (measured 2026-12-09, no LLM involved)

| Category | Questions | Right page ranked 1st | in top 3 | in top 6 | MRR |
|---|---|---|---|---|---|
| text | 7 | 6 | 7 | 7 | 0.93 |
| table | 7 | 7 | 7 | 7 | 1.00 |
| figure | 7 | 6 | 7 | 7 | 0.93 |
| calculation | 7 | 7 | 7 | 7 | 1.00 |
| **all answerable** | **28** | **26 (93%)** | **28** | **28 (100%)** | **0.96** |

Not-in-book questions: the similarity gate (best cosine similarity < 0.50) stops **2 of 7** before
the LLM (N1 France 0.40, N3 XGBoost 0.49). The other five are about machine learning and look
similar to the book (0.59–0.72), so the LLM has to refuse them.

### Answers (full pipeline with the LLM)

> **Pending:** no LLM key was available when this report was written. After adding a key to
> `.env`, run `python -m eval.run_eval` and copy the summary table from `eval/results.md` here.

| Category | Questions | Correct answer | Correct source |
|---|---|---|---|
| text | 7 | – | – |
| table | 7 | – | – |
| figure | 7 | – | – |
| calculation | 7 | – | – |
| not in book | 7 | – | – |
| **total** | **35** | **–** | **–** |

Model: Gemini 2.5 Flash, temperature 0, top 6 chunks.

## Mistakes and why they happen

1. **The similarity gate cannot catch "in-domain" questions the book does not answer.**
   N2 (Adam's default learning rate) scores 0.71, N5 (dropout rate) 0.71 and N6 (silhouette
   formula) 0.72, which is *higher* than the answerable question T2 (data leakage, 0.64). The
   passages are about the same topic (optimisers, regularisation, clustering), just without that
   fact, so no threshold separates them. *Why:* similarity measures topic, not whether the answer
   is present. *What handles it:* the prompt rule "answer only from the passages, otherwise
   answerable = false"; the gate only saves LLM calls for clearly unrelated questions.

2. **F3 (ROC curve) ranks the definition text above the figure.** For "which classifier has the
   higher AUC", rank 1 is Definition 5.3.4 (ROC curve, page 26) and the figure that holds the two
   AUC values (Figure 5.3.1, page 27) is rank 2. Both have similarity 0.79, and BM25 prefers the
   definition because it repeats "ROC" and "AUC" more often. The figure is still sent to the LLM,
   so the answer is not affected, but with top-1 retrieval it would be. *Why:* the figure's
   numbers live in a generated description, which uses the words less often than the book's text.

3. **T7 (false premise about lasso) ranks the chapter summary first.** The Chapter 3 summary on
   page 19 has the bullet "Ridge and lasso penalties control overfitting; lasso also selects
   features", so it beats the Regularisation section on page 18 (rank 2–3). The correct passage and Table 3.5.1 are both in the top 3, but the summary
   bullet is less precise. *Why:* summaries repeat the key words of a whole chapter in a few lines,
   which both BM25 and the embedding reward.

4. **Extraction mistakes found while building (fixed).** These would have given wrong citations:
   * Chapter numbers on even pages are a separate text block, so the parser first labelled the
     Chapter 5 exercises as "Chapter 3 Exercises". Fixed by joining the number block with the title.
   * LaTeX places figures where they fit, so Figure 3.4.1 is printed after the 3.5 heading and was
     cited as section 3.5. Fixed by taking a figure's or table's section from its own number.
   * Words hyphenated at a line end: "seventy-five" in one caption is still read as "seventyfive"
     (the word is not in the book's vocabulary elsewhere, so the join rule cannot tell).

When the LLM results are in, add the failures that run shows here: the question, what the
chatbot said, and why (retrieval missed it, the figure description was wrong, the LLM refused
too early or answered from its own knowledge, or the grading words were too strict).
