# 10. Quality Requirements

The quality goals from §1 made concrete as scenarios.

## Quality tree

```mermaid
flowchart LR
    q["Quality"]
    fs["Functional suitability"]
    rel["Reliability"]
    sec["Security"]
    por["Portability"]
    mai["Maintainability"]
    perf["Performance efficiency"]
    q --> fs
    q --> rel
    q --> sec
    q --> por
    q --> mai
    q --> perf
    fs --> QS1["QS-1 table answer"]
    fs --> QS2["QS-2 calculation"]
    fs --> QS3["QS-3 not in the book"]
    rel --> QS4["QS-4 LLM down"]
    rel --> QS5["QS-5 vision fails"]
    rel --> QS6["QS-6 stale index"]
    sec --> QS7["QS-7 hostile expression"]
    sec --> QS8["QS-8 bad input"]
    por --> QS9["QS-9 no vision model"]
    mai --> QS10["QS-10 tests without key"]
    perf --> QS11["QS-11 answer time"]
```

## Quality scenarios

| ID | Quality | Scenario | Measure | Related requirement |
|----|---------|----------|---------|---------------------|
| QS-1 | Functional suitability | Evaluator → asks a question answered only in a table → the answer quotes the right cells and cites the table | 6 of 7 table questions in the latest run: TB2 got a 429 from the LLM Provider and was right when asked again (`TEST_REPORT.md`) | FR-02, FR-06 ([RTM](../05-rtm/README.md#functional-requirements)) |
| QS-2 | Functional suitability | Evaluator → asks a calculation → Python computes it with the book's formula and the working is shown | 5–6 of 7 calculation questions per run; C3 and C6 are not stable (`TEST_REPORT.md`) | FR-07, FR-08 ([RTM](../05-rtm/README.md#functional-requirements)) |
| QS-3 | Functional suitability | Evaluator → asks something the book does not answer → "I don't know", `sources: []` | 7 of 7 "not in book" questions in the latest run (`TEST_REPORT.md`) | FR-09 ([RTM](../05-rtm/README.md#functional-requirements)) |
| QS-4 | Reliability | The LLM Provider returns 429 or 5xx → the call is retried with backoff, then the API returns 503 with the reason | Up to `LLM_MAX_RETRIES` (3) retries; `tests/test_llm.py`, `tests/test_api.py` | NFR-03 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| QS-5 | Reliability | The vision model fails → the question is asked again with text only | `tests/test_multimodal.py` | NFR-03 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| QS-6 | Reliability | The server starts with an index from an older format or other models → it rebuilds the index | `tests/test_multimodal.py` | NFR-06 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| QS-7 | Security | The LLM returns an expression that tries to run code or hang (`__import__('os')`, `(9**99)**99`) → it is refused, no number is given | `tests/test_calculator.py` | NFR-04 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| QS-8 | Security | A client sends an empty, too long or wrong-type question → 422 with a readable message | `MAX_QUESTION_CHARS` = 1000; `tests/test_api.py` | NFR-05 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| QS-9 | Portability | An evaluator runs the tool without a vision model or vision key → figures are still searchable and answerable from the committed descriptions | 18 descriptions in `data/figure_descriptions.json` | NFR-02 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| QS-10 | Maintainability | A developer runs `pytest` without a key and without the PDF → the tests run (PDF tests skip) | `tests/conftest.py` | NFR-07 ([RTM](../05-rtm/README.md#non-functional-requirements)) |
| QS-11 | Performance efficiency | Evaluator → asks a question → the answer comes back | Median 3.7 s per question in one recorded run with NVIDIA NIM (`TEST_REPORT.md`); target not defined | NFR-08 ([RTM](../05-rtm/README.md#non-functional-requirements)) |

**Evidence:** `TEST_REPORT.md`, `tests/`, `app/config.py`, `data/figure_descriptions.json`
