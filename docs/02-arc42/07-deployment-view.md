# 7. Deployment View

Where the PDF Chatbot runs and how it is configured.

Diagram: [C4 deployment diagram](../03-c4-model/05-deployment.md)

## Infrastructure

The repository supports three ways to run; no online hosting is configured.

| Environment | How it runs | Reached at |
|-------------|-------------|------------|
| Local | Python virtual environment; `uvicorn app.main:app --port 8000` | `http://localhost:8000` (web page), `/docs` (OpenAPI) |
| Docker Compose | One service `chatbot` from the `Dockerfile` (python:3.13-slim, non-root user, both embedding models built in); volumes `index` and `state`; the PDF bind-mounted read-only | `http://localhost:8000` |
| Kaggle | `notebooks/kaggle_test.ipynb` writes the project files, runs the tests, builds the index and asks example questions; the API is called through FastAPI's `TestClient` | Inside the notebook |

## Build and run

As documented in `README.md` (not run for these docs):

```bash
pip install -r requirements.txt
cp /path/to/Machine_Learning_Essentials.pdf data/
cp .env.example .env              # then add one LLM key
python -m scripts.build_index     # optional: the server builds the index on first start
uvicorn app.main:app --port 8000

docker compose up --build         # Docker: same port

pytest                            # unit and API tests, no key needed
python -m eval.run_eval           # the 35 test questions through the real LLM
python -m scripts.make_kaggle_notebook   # rebuild the notebook after code changes
```

The Docker image has a health check on `GET /health` every 30 s, with a 120 s start period for
building the index.

## Configuration

Names only; values live in a local `.env` (git-ignored) or the platform's secrets.

| Environment variable | Purpose | Required |
|----------------------|---------|----------|
| `LLM_PROVIDER` | `gemini` (default), `groq` or `nim` | No |
| `GEMINI_API_KEY` | Key for Gemini | Yes, for the Gemini provider |
| `GEMINI_MODEL` | Gemini model name (default `gemini-2.5-flash`) | No |
| `GROQ_API_KEY` | Key for Groq | Yes, for the Groq provider |
| `GROQ_MODEL`, `GROQ_VISION_MODEL` | Groq text model; optional vision model | No |
| `NVIDIA_API_KEY` | Key for the hosted NVIDIA NIM API | Yes, for hosted NIM (not for a self-hosted NIM) |
| `NIM_MODEL`, `NIM_VISION_MODEL`, `NIM_BASE_URL` | NIM text model, vision model, and the API address | No |
| `VISION`, `MAX_IMAGES` | Send figure pictures to a vision model (on), at most 2 | No |
| `IMAGE_EMBED_MODEL`, `IMAGE_WEIGHT`, `IMAGE_POOL` | Picture search model (`none` switches it off), its fusion weight (0.2) and pool (3) | No |
| `EMBED_MODEL`, `TOP_K`, `MIN_SIMILARITY` | Text embedding model, chunks per question (6), "I don't know" gate (0.50) | No |
| `PDF_PATH`, `INDEX_DIR`, `FIGURES_DIR`, `FIGURE_DESCRIPTIONS`, `HISTORY_DB`, `EMBED_CACHE` | File locations | No |
| `LLM_TIMEOUT_S`, `LLM_MAX_RETRIES` | LLM timeout (60 s) and retries (3) | No |
| `PRICE_INPUT_PER_M`, `PRICE_OUTPUT_PER_M` | Prices per million tokens, only for the cost estimate | No |
| `MAX_QUESTION_CHARS` | Longest accepted question (1000) | No |

**Evidence:** `Dockerfile`, `docker-compose.yml`, `.env.example`, `app/config.py`, `README.md`,
`scripts/make_kaggle_notebook.py`
