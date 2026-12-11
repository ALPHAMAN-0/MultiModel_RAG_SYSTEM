---
status: accepted
date: 2026-12-11
decision-makers: project maintainers
---

# Do the arithmetic in Python from steps the LLM writes

## Context and Problem Statement

Some questions need a calculation with the book's formula or fitted model (the house price,
Bayes' rule, the sigmoid, a gradient-descent step). LLMs make arithmetic mistakes, and the task
suggests doing the arithmetic in Python and showing the working. How should calculations be done?

## Decision Drivers

* The number must be exactly right and the working visible.
* The formula must come from the book, not from the LLM's general knowledge.
* Evaluating text from an LLM must be safe (no code execution).

## Considered Options

* The LLM writes the book's formula and each step as an expression, writes `{{step_name}}` where a
  result goes, and Python evaluates the steps with an AST whitelist
* The LLM does the arithmetic itself
* The LLM writes Python code that is executed (inferred)

## Decision Outcome

Chosen option: "LLM-written steps, evaluated by an AST whitelist in Python", because it keeps the
LLM's job to choosing the formula and the numbers, while every result is computed exactly and
safely, and the working can be shown under the answer.

### Consequences

* Good, because only numbers, `+ - * / ** %`, brackets, earlier step names and
  `exp, log, sqrt, abs, min, max, round` are allowed; `eval` is never used; huge exponents and
  long expressions are refused.
* Good, because a step that fails gives no number and says so, instead of a sentence with a hole.
* Good, because sentences with numbers the LLM worked out itself are removed. Since 2026-12-11 this
  check runs before the placeholders are filled: a written-out number must be an input (from the
  question or a passage the answer cites) or the final result. The looser check let "two years
  multiply the odds by about 0.50" through, where 0.50 was the one-year factor.
* Bad, because the LLM still chooses the formula: for test C6 it sometimes builds on the book's
  rounded "about 1.5" instead of the exact rule. A prompt rule (compute with the exact rule)
  raised C6 from 2 of 5 to 5 of 5 tries, but not every run (TEST_REPORT.md).
* Bad, because a removed sentence is sometimes a correct explanation ("FP = 300 − 95 = 205").

### Confirmation

`tests/test_calculator.py` covers the allowed and refused expressions (including attempts to make
it hang); `tests/test_api.py` covers placeholders, removed sentences and failed calculations.

## Pros and Cons of the Options

### The LLM does the arithmetic itself

* Good, because no extra code is needed.
* Bad, because LLM arithmetic is sometimes wrong, and nothing would catch it (README "Maths").

### The LLM writes Python code that is executed

* Good, because any calculation could be expressed (inferred).
* Bad, because running model-written code needs a sandbox (inferred).

## More Information

Backfilled on 2026-12-11 from the code. Evidence: `app/calculator.py`, `app/pipeline.py`
(`_only_computed_numbers`), `app/prompts.py` (rule 6), README "Maths". Points marked (inferred) are
reconstructed. The check of written-out numbers was added on 2026-12-11 (commit `fb6c096`) and made
stricter later the same day.
