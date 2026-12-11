# 4. Solution Strategy

The main ideas behind the design, and where each decision is recorded.

| Goal or problem | Approach | Decision |
|-----------------|----------|----------|
| Top-level structure | One Python process (FastAPI) holds the whole pipeline; a static web page; offline scripts that reuse the same `app/` modules; all state in files (index, figures, SQLite) | Inferred from code |
| Tables, figures and formulas must survive extraction | Read PyMuPDF text blocks with font size and position; repair table grids; find figures as the area above their caption; rebuild fractions from the fraction bar | [ADR-0002](../04-adr/0002-parse-the-pdf-by-layout-with-pymupdf.md) |
| Never cut a table, formula or worked example | One chunk per table, figure and worked example; other text packed within one section and page up to ~1200 characters | [ADR-0003](../04-adr/0003-chunk-by-structure-up-to-1200-characters.md) |
| Find the right passage, including exact names and table numbers | Local bge-small embeddings in a FAISS flat index, BM25, reciprocal rank fusion, named labels first | [ADR-0004](../04-adr/0004-hybrid-local-retrieval-with-faiss-and-bm25.md) |
| Facts that exist only inside a figure | Committed vision descriptions + text inside the figure; picture search with jina-clip-v1; the PNG sent to a vision LLM with a text fallback | [ADR-0005](../04-adr/0005-figures-as-descriptions-pictures-and-vision-answers.md) |
| Calculations must be exact and shown (quality goal 1) | The LLM writes the book's formula and steps; Python evaluates them with an AST whitelist and fills `{{placeholders}}`; written-out numbers are checked | [ADR-0006](../04-adr/0006-do-arithmetic-in-python-from-llm-written-steps.md) |
| Never answer from general knowledge (quality goal 1) | Three layers: missing-label check, similarity gate, prompt rules with `"answerable": false` | [ADR-0007](../04-adr/0007-say-i-dont-know-in-three-layers.md) |
| Reliability (quality goal 2) | Degraded start instead of a crash; LLM retries; vision falls back to text; index rebuilt when its format or models change | Inferred from code (`app/main.py`, `app/llm.py`, `app/store.py`) |
| Security (quality goal 3) | Keys only in environment variables; `eval` never used; input validation in Pydantic | Inferred from code (`app/config.py`, `app/calculator.py`, `app/schemas.py`) |
| Portability (quality goal 4) | CPU-only ONNX models; Docker image with the models built in; one self-contained Kaggle notebook | Inferred from code (`Dockerfile`, `scripts/make_kaggle_notebook.py`) |
| LLM choice | Any of three providers over plain HTTPS with httpx, temperature 0, JSON reply; NVIDIA NIM was used for the evaluation | Inferred from code (`app/llm.py`), `AI_USAGE.md` |

**Evidence:** `app/`, `Dockerfile`, `scripts/make_kaggle_notebook.py`, `README.md`, `docs/04-adr/`
