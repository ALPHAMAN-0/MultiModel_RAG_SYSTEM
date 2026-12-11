# 2. Architecture Constraints

What the design had to accept from the start.

## Technical

| Constraint | Background / evidence |
|------------|-----------------------|
| Python 3.11–3.13; the Docker image uses Python 3.13 | `pyproject.toml` (`requires-python = ">=3.11"`), `Dockerfile` (`python:3.13-slim`) |
| FastAPI for the API | Required by the task; `requirements.txt` pins FastAPI 0.165.2, Uvicorn 0.56.0, Pydantic 2.14.4 |
| The book is the only source of answers | Task; `app/prompts.py` rule 1 |
| `POST /ask` returns `{"answer", "sources": [{"section", "page", "type", "label"}]}`, `page` is the PDF page (1–48) | Task API format; `app/schemas.py` (`AskResponse`, `Source`) |
| The book PDF is not in the repository | `.gitignore` (`data/*.pdf`); README "How to run" |
| The figures are vector drawings, not image files | README "Figures"; `app/figures.py` |
| An LLM through an API with a free plan, or a local model | Task; `app/llm.py` supports Gemini, Groq and NVIDIA NIM (also self-hosted NIM via `NIM_BASE_URL`) |
| The LLM key is kept in an environment variable | Task; `app/config.py`, `.env.example` |
| CPU only, no PyTorch | `requirements.txt` (fastembed with ONNX Runtime, `faiss-cpu`) |

## Organisational

| Constraint | Background / evidence |
|------------|-----------------------|
| Home task for an internship application, with a required API format | `app/schemas.py` ("Exactly the format NidusLab asked for"), `README.md` |
| AI tools are allowed, but their use must be documented honestly | `AI_USAGE.md` |
| Single maintainer | `git log` shows one author (inferred: no other contributors) |

## Conventions

| Constraint | Background / evidence |
|------------|-----------------------|
| Ruff lint, line length 120, rules E, F, I, B, UP | `pyproject.toml` |
| Each module starts with a docstring that explains *why*, not only what | `app/*.py` |
| Settings come only from environment variables, read once in one place | `app/config.py` |
| Tests in `tests/`, named `test_*`, run with `pytest` | `pyproject.toml`, `tests/` |
| Commit messages are short imperative sentences ("Add multimodal support for image search and processing") | `git log` |

**Evidence:** `pyproject.toml`, `requirements.txt`, `Dockerfile`, `.gitignore`, `app/schemas.py`,
`app/config.py`, `AI_USAGE.md`
