# 11. Risks and Technical Debt

Known problems, highest priority first.

| ID | Risk or debt | Evidence | Impact | Suggested mitigation |
|----|--------------|----------|--------|----------------------|
| R-1 | Calculation answers depend on the LLM choosing the formula and the numbers. The fraud question (C3) is right in about 2 of 5 tries; the credit question (C6) sometimes builds on the book's rounded "about 1.5" | `TEST_REPORT.md` (mistakes 1 and 2), `app/prompts.py` rule 6 | A correctly computed but wrong result; or a refusal of a part the book does answer | Link each chapter exercise to the worked example it uses (in the chunker or the passages), not only a prompt rule |
| R-2 | No authentication: `/history/{session_id}` and `/metrics` are open to anyone who can reach the server | README "Endpoints" | Chat history can be read by anyone who guesses a session id | Put the server behind authentication before exposing it |
| R-3 | The vision answers were not measured on the live API: the hosted NIM vision models returned 503 on 2026-12-11 | README "What does not work well yet", `TEST_REPORT.md` | Figure answers come from the text fallback; the picture path is covered by unit tests only | Evaluate the figure questions again when a vision model answers |
| R-4 | The parser is tuned to this book's LaTeX layout (font sizes, caption below figure, table repair rules) | README, `app/parser.py`, `app/tables.py` | Another PDF may lose tables or sections silently | Check a new PDF with `scripts/inspect_pages.py` first |
| R-5 | The number check removes sentences whose numbers the LLM wrote itself, including correct explanations ("FP = 300 − 95 = 205") | README "What does not work well yet", `app/pipeline.py` | Shorter, less fluent calculation answers; the result and working are kept | Ask the LLM to use placeholders for intermediate values too (prompt), and measure |
| R-6 | Only calculation answers are checked for invented numbers | README | Arithmetic in a non-calculation answer is not caught | Run the same number check on every answer that has numbers |
| R-7 | Free-tier rate limits: two evaluation runs on 2026-12-11 each lost one question to a 429 from NVIDIA NIM | `eval/run_eval.py` (`--delay`), README "Free-tier limits" | Lost answers under load; flaky evaluation runs | Keep the delay between questions; a paid or local model for heavy use |
| R-8 | No CI: tests and lint run only by hand | No .github/workflows folder in the repository | A change can break the tests unnoticed | Add a workflow that runs `pytest` and `ruff check` on each push |
| R-9 | Answers vary between runs even at temperature 0 (T7 and C6 failed in some runs and passed in others with the same code) | `TEST_REPORT.md` | One evaluation run is a sample, not a guarantee | Report results over several runs |

**Evidence:** `README.md`, `TEST_REPORT.md`, `app/pipeline.py`, `app/prompts.py`, `app/parser.py`,
`eval/run_eval.py`
