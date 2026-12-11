---
status: accepted
date: 2026-12-09
decision-makers: project maintainers
---

# Say "I don't know" in three layers

## Context and Problem Statement

The chatbot must say "I don't know" when the book has no answer, never answer from the LLM's
general knowledge, and correct a question built on a false premise. Many unanswerable questions
are about machine learning (Adam's default learning rate), so they look similar to the book. How
should the chatbot decide that the book has no answer?

## Decision Drivers

* Never invent an answer or a source.
* Do not refuse a question the book does answer.
* Save LLM calls on clearly unrelated questions.

## Considered Options

* Three layers: a label check, a similarity gate (best cosine < 0.50), and prompt rules with
  `"answerable": false`
* Prompt rules only
* An "out-of-vocabulary" gate: refuse when a distinctive question word is not in the book

## Decision Outcome

Chosen option: "Three layers", because each layer catches what the others cannot: a missing
table number, clearly unrelated questions without an LLM call, and in-domain questions that only
the LLM, reading the passages, can judge.

### Consequences

* Good, because "What does Table 9.9.9 compare?" gets "The book has no Table 9.9.9" without the LLM.
* Good, because unrelated questions (capital of France, 0.40) are stopped before the LLM.
* Good, because when `answerable` is false the API forces the answer to start with
  "I don't know" and returns `sources: []`.
* Bad, because in-domain questions (0.59–0.72) score higher than some answerable ones (0.64), so
  no threshold separates them; the prompt decides (TEST_REPORT.md, mistake 3).
* Bad, because the LLM sometimes refuses a whole question when only part is missing (test C3).

### Confirmation

`tests/test_api.py` covers the gate, missing labels, "I don't know" with empty sources and
off-topic follow-ups. The 7 "not in book" test questions are in `eval/questions.json`.

## Pros and Cons of the Options

### Prompt rules only

* Good, because it is one mechanism.
* Bad, because every unrelated question costs an LLM call, and a missing table number can be
  missed when search returns other tables.

### An out-of-vocabulary gate

* Good, because it costs nothing at question time.
* Bad, because "Adam", "silhouette" and "dropout" are in the book (3, 3 and 2 times), so it would
  not catch those questions, and it would refuse good ones asked in other words ("L1
  regularisation", "kNN"). Proposed by a review agent and not used (AI_USAGE.md).

## More Information

Backfilled on 2026-12-11 from the code. Evidence: `app/pipeline.py` (`is_off_topic`,
`missing_labels`), `app/store.py` (`unknown_labels`), `app/prompts.py` (rules 1–3), `app/config.py`
(`MIN_SIMILARITY`), README "Answering only from the book", AI_USAGE.md "One AI idea I did not use".
