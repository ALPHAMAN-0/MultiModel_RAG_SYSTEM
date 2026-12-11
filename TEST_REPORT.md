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

There are also **133 unit and API tests** (`pytest`), which do not need a key: the required JSON
format, empty / too long / wrong-type questions (422), LLM errors and bad LLM replies (503),
a missing or unreadable PDF, a question about a table the book does not have, unexpected errors
(JSON 500, or an `error` event in the stream), the calculator (including attempts to make it
hang), which numbers may stand in a calculation answer, the chunker on the real PDF (15 tables,
18 figures, 4 equations, 10 worked examples, none of them split, both contents pages skipped),
chat history, and the multimodal
part (picture search, which figure pictures are sent, the request format for each provider, the
fallback to text when a picture request fails or returns broken JSON, figure PNGs rendered again
when a saved index is loaded without them, and an image model that cannot load).

## Results

### Retrieval (measured 2026-12-11 with picture search, no LLM involved)

| Category | Questions | Right page ranked 1st | in top 3 | in top 6 | MRR |
|---|---|---|---|---|---|
| text | 7 | 6 | 7 | 7 | 0.93 |
| table | 7 | 7 | 7 | 7 | 1.00 |
| figure | 7 | 7 | 7 | 7 | 1.00 |
| calculation | 7 | 6 | 7 | 7 | 0.93 |
| **all answerable** | **28** | **26 (93%)** | **28** | **28 (100%)** | **0.96** |

(The text-only search of 2026-12-09 had figure 6/7 and calculation 7/7 ranked first; picture search
changed that, see the next table. Removing the second contents page from the index, which had been
indexed as "Preface", changed none of these numbers.)

### Picture search (measured 2026-12-11, no LLM involved)

First the image model alone: each figure question compared only with the 18 figure pictures
(no description, no text search).

| model | right figure 1st | in top 3 | figure Qs best score | other Qs best score |
|---|---|---|---|---|
| CLIP ViT-B/32 | 5/7 | 7/7 | 0.30-0.34 | 0.19-0.33 |
| nomic-embed-vision v1.5 (quantized) | 4/7 | 6/7 | 0.06-0.09 | 0.04-0.09 |
| **jina-clip-v1** (chosen) | **6/7** | **7/7** | 0.19-0.28 | -0.01-0.25 |

The scores of figure questions and other questions overlap for every model, so a picture match
cannot decide alone; it is one more ranking in the fusion. Then the whole search with different
weights for the picture ranking (a text ranking has weight 1):

| picture weight | right page in top 6 | right page 1st | MRR | figure Qs: figure 1st | figures in the top 6 of non-figure Qs |
|---|---|---|---|---|---|
| 0 (text only) | 28/28 | 26/28 | 0.964 | 5/7 | 7 questions |
| **0.2** (chosen) | **28/28** | **26/28** | **0.964** | **7/7** | 8 |
| 0.3 | 28/28 | 25/28 | 0.946 | 7/7 | 9 |
| 0.5 | 28/28 | 23/28 | 0.911 | 7/7 | 9 |
| 1.0 | 28/28 | 22/28 | 0.893 | 7/7 | 15 |

At 0.2 the figure itself is first for all 7 figure questions (F3's ROC figure and F6's
gradient-descent figure used to come second), and no other number gets worse. Which pictures go to the vision model
(a figure in the top 3 and within 0.05 of the best similarity): exactly the right figure for each of
F1 to F7, plus the sigmoid plot for C4 and the gradient-descent plot for C5, and a nearby figure for
three not-in-book questions (N2, N4, N7), which must still be refused.

Not-in-book questions: the similarity gate (best cosine similarity < 0.50) stops **2 of 7** before
the LLM (N1 France 0.40, N3 XGBoost 0.49). The other five are about machine learning and look
similar to the book (0.59–0.72), so the LLM has to refuse them.

### Answers (full pipeline with the LLM, measured 2026-12-11)

Model: `nvidia/nemotron-3-ultra-550b-a55b` on the hosted NVIDIA NIM API, temperature 0, top 6
chunks, with the multimodal code (picture search on). **The vision model could not be used in this
run:** NVIDIA's hosted API answered every request that carried a picture with `503 content safety
screening is temporarily unavailable` (text requests worked). So each figure question first tried the
vision model, got the 503, and was answered from the text passages; this run measures the fallback,
not the vision answers. Median time per question 3.7 s (figure questions 4.4-10.3 s, because of the
failed picture request first); about 2,200 prompt tokens and 80 answer tokens per LLM call.
The grader is automatic (required words, cited page and label), and I also read every answer
against the book, because a keyword check can pass a wrong answer (see mistake 2).

| Category | Questions | Correct answer | Correct source |
|---|---|---|---|
| text | 7 | 7 | 7 |
| table | 7 | 6 | 6 |
| figure | 7 | 7 | 7 |
| calculation | 7 | 6 | 7 |
| not in book | 7 | 7 | 7 |
| **total** | **35** | **33 (94%)** | **34 (97%)** |

The table is run 5. TB2 got no answer at all: NVIDIA's API returned `429 Too Many Requests`, even
with 7 seconds between questions. Asked again on its own, TB2 was answered correctly with the right
source, so without the rate limit the run is 34/35, and the only wrong answer is C3. All four of
Mr. X's questions are answered correctly (TB2 in the second try): TB1 (k-NN and kernel SVM,
Table A.1.1), F1 (reject, Figure 7.1.1), C1 (179.5 thousand dollars, page 16) and TB2 (no, only
lasso, Table 3.5.1). The full answers are in `eval/results.md` and `eval/results.json`.

| Run | Code | Grader | Read by hand |
|---|---|---|---|
| 1 | first version | 34/35 | 33/35: C6 passed the grader but was wrong |
| 2 | + book formula shown, honest calculation failures, citation fallback; C6 grading made strict | 33/35 | 32/35: C2 passed the grader but its first sentence was wrong |
| 3 | + numbers the LLM computed itself are removed (mistake 2) | 34/35 | 34/35 |
| 4 | + multimodal (picture search; the vision model was unavailable, so text fallback) | 33/35 | 33/35: C3, and C6 used the rounded 1.5 (3.375) |
| 5 | + two prompt rules for calculations, stricter number check, second contents page skipped (mistakes 1, 2 and 5) | **33/35** | **34/35** without the rate limit: C3; TB2 lost to a 429 (calculation answers read by hand) |

While making the run 5 changes, four more full runs gave 33, 34, 33 and 32 out of 35. The extra
failures were a 429 (N4), T7 calling a false-premise question unanswerable, and C6 using the
rounded 1.5; each passed in the other runs with the same code.

C6 is not stable from run to run. Asking only C6 again, the multimodal code gave the right 3.32 in 4
of 7 tries, and the previous prompt (without the sentence about pictures) in 2 of 3. In run 4 C6 got
the same 6 passages in the same order as in run 3 and no picture, so the multimodal change did not
cause it; the LLM chooses between two formulas the book gives (see mistake 2).

The answers change a little between runs even at temperature 0, so one run is a sample, not a
guarantee.

## Mistakes and why they happen

1. **C3: recall "cannot be calculated" (still wrong).** *Question:* "The fraud model's threshold
   is lowered and it now flags 300 transactions, 95 of them fraudulent. What are its precision and
   recall?" *Expected:* precision 95/300 = 31.7 %, recall 95/100 = 95 %. *The chatbot said:*
   precision 31.7 % (right), but "recall cannot be calculated because the total number of
   fraudulent transactions is not stated". *Why:* not a search miss. The passage with the missing
   number ("A fraud detector is tested on 10 000 transactions, 100 of which are fraudulent", worked
   example, page 26) was ranked 2nd and sent to the LLM. The question is Exercise 5.1, which says
   "the fraud model" and means that worked example, but the LLM did not connect the two. I tried
   one extra prompt rule ("a number the question leaves out comes from the example it refers to");
   the answer did not change in two tries, so I removed the rule again. At least the failure is the
   safe kind: the LLM refuses the part it cannot support instead of inventing a number.

   Run 5 names the cause in the prompt: many questions are the book's own exercises, an exercise
   about "the ... model" builds on the chapter's worked example about the same thing even when it
   is named differently, and a changed threshold changes what is flagged, not how many true cases
   exist. Asked 5 times each, C3 was right **0 of 5** times with the old prompt and **2 of 5** with
   the new one, and it was wrong again in run 5, so the rule helps but is not reliable. In one
   answer the LLM even names the 100 frauds of the worked example, but says the exercise "does not
   confirm that the same dataset applies". The rule does not make it borrow numbers where it should
   not: asked about a spam filter the book gives no numbers for, it still refused to give the recall.

2. **C6 and C2: the LLM wrote its own number next to Python's correct one (fixed).** Rule 6 of the
   prompt says the LLM must write `{{step_name}}` and never a computed number, but sometimes it does
   both.
   * C6 (run 2): the Python working said `exp(0.4)^3 = 3.32`, while the sentence above it said
     "multiply the odds by about 3.375" (1.5^3, from the book's rounded "about 1.5").
   * C2 (run 2): the working said `ppv = 0.6786`, while the sentence said "1000/1450 ≈ 69%".

   *Why it was missed at first:* the grader looks for required words anywhere in the answer, so C2
   passed because `0.6786` was in the working, and C6 passed in run 1 because the accepted phrase
   "3.3" is part of "3.375". I found both by reading the answers. *Fixes:* C6 now requires "3.32" and
   rejects "3.375". In the code, every number in the sentences of a calculation answer must come
   from the question, the retrieved passages or a Python step (also as a percentage or in thousands).
   A sentence with any other number is removed, and if the Python result is no longer stated, it is
   put first ("Result (computed in Python): ... = 3.32"). In run 3 this removed the 3.375 sentence in
   C6, and in C2 a sentence whose numbers were right but were worked out by the LLM ("450 test
   positive"). The rule is strict on purpose: a shorter answer is better than a wrong number.

   In run 4, C6 failed in a way this check cannot catch: the LLM took the book's rounded "about 1.5
   per late payment" as the formula, and Python correctly computed 1.5^3 = 3.375. Both the formula
   and the number come from the book, so nothing is invented; it is the less exact of the two formulas
   the book gives (e^(0.4 × 3) = 3.32). This is the "LLM still chooses the formula" limit in the README.

   Run 5 adds a prompt rule: compute with the exact rule, never build on a value the text rounds to
   illustrate it ("about 1.5"); plain mathematics (what a natural logarithm is) may be used to apply
   a rule the passages state. The book's own definition ("the log-odds is the natural logarithm of
   the odds", page 20) is usually not among the 6 passages for C6, which is why the LLM fell back on
   the rounded 1.5. Asked 5 times each, C6 was right **2 of 5** times with the old prompt and
   **5 of 5** with the new one, and right in run 5; but in the five full runs made with the new
   rule it still failed twice, so it is better, not fixed.

   **The number check was too loose (fixed in run 5).** A new question of the same kind ("a weight
   of −0.7, by what factor do 2 more years multiply the odds?") got the right Python result, 0.2466,
   but one sentence said "two more years multiply the odds by about 0.50". The check let it through
   for three reasons: 0.50 matched a Python step (the one-year factor, 0.4966), "0.5" was in an
   unrelated retrieved passage, and "500" in another passage matched at the thousands scale. Now the
   check runs before the `{{placeholders}}` are filled: a number the LLM writes out must be an input
   (in the question or a passage the answer *cites*) or the final result. The first version of this
   fix also refused the final result, and in one run C4 lost its only sentence with the answer: the
   "1" in `1 / (1 + e^(−z))` was taken as the result being stated, so "Result (computed in Python)"
   was not added. Found by reading the C4 answer (the grader passed it, because the working still
   showed 0.8808); fixed by allowing the final result and not counting inputs as the result.

3. **The similarity gate cannot catch "in-domain" questions the book does not answer.**
   N2 (Adam's default learning rate) scores 0.71, N5 (dropout rate) 0.71 and N6 (silhouette
   formula) 0.72, which is *higher* than the answerable question T2 (data leakage, 0.64). The
   passages are about the same topic (optimisers, regularisation, clustering), just without that
   fact, so no threshold separates them. *Why:* similarity measures topic, not whether the answer
   is present. *What handles it:* the prompt rule "answer only from the passages, otherwise
   answerable = false". It worked for all five such questions (N2 and N4 to N7), and each answer
   names what the book does say ("the book defines dropout (Definition 8.4.1) but does not
   recommend a rate"). The gate only saves the LLM call for clearly unrelated questions.

4. **Exercises and summaries outrank the passage with the answer.** Exercise questions repeat the
   wording of a calculation question almost word for word, so they rank first: for C1 (house price)
   Exercise 3.1 on page 19 is rank 1 and the worked example with the model (page 16) is rank 2; for
   C3 Exercise 5.1 is rank 1. In the same way the Chapter 3 summary ("lasso also selects features")
   ranks above the Regularisation section for T7, and for F3 the ROC definition ranks above the
   figure that holds the two AUC values. In every case the right passage is still in the top 6, so
   the answers were not affected, but with fewer chunks they would be. *Why:* exercises and summaries
   repeat the key words of a section in a few lines, which both BM25 and the embedding reward.

5. **Extraction mistakes found while building (fixed).** These would have given wrong citations:
   * Chapter numbers on even pages are a separate text block, so the parser first labelled the
     Chapter 5 exercises as "Chapter 3 Exercises". Fixed by joining the number block with the title.
   * LaTeX places figures where they fit, so Figure 3.4.1 is printed after the 3.5 heading and was
     cited as section 3.5. Fixed by taking a figure's or table's section from its own number.
   * The second contents page (PDF page 4) was indexed as two "Preface" chunks full of dot leaders,
     because the contents check counted blocks with leaders (at least 5) and that page has only 3,
     one per chapter. Found on 2026-12-11 when a contents chunk showed up in the passages for N5;
     fixed by counting the leaders themselves (183 on that page, none on any body page).
   * Words hyphenated at a line end: "seventy-five" in one caption is still read as "seventyfive"
     (the word is not in the book's vocabulary elsewhere, so the join rule cannot tell).
