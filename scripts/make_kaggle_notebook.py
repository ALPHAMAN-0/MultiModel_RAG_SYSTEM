"""Build notebooks/kaggle_test.ipynb: one self-contained notebook that runs and tests
the whole project on Kaggle (or any Jupyter).

    python -m scripts.make_kaggle_notebook

The notebook writes every project file itself (one %%writefile cell per file), so it
needs no access to the (private) GitHub repository. Only the book PDF and an LLM key
are added on Kaggle. Run this script again after changing the code, so the notebook
holds the current files.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "notebooks" / "kaggle_test.ipynb"

# (heading, files) in the order the notebook writes them
GROUPS = [
    ("The chatbot (`app/`)", [
        "app/config.py", "app/text.py", "app/parser.py", "app/tables.py", "app/figures.py", "app/images.py",
        "app/chunker.py", "app/store.py", "app/indexing.py", "app/llm.py", "app/prompts.py",
        "app/calculator.py", "app/schemas.py", "app/history.py", "app/metrics.py",
        "app/pipeline.py", "app/streaming.py", "app/main.py",
    ]),
    ("Figure descriptions written by the vision model (`data/`)", ["data/figure_descriptions.json"]),
    ("The web page the API serves (`static/`)", ["static/index.html", "static/app.js", "static/style.css"]),
    ("Evaluation: 35 test questions and the grader (`eval/`)", ["eval/run_eval.py", "eval/questions.json"]),
    ("Unit tests (`tests/`)", [
        "pyproject.toml", "tests/conftest.py", "tests/test_api.py", "tests/test_calculator.py",
        "tests/test_chunker.py", "tests/test_history.py", "tests/test_llm.py", "tests/test_multimodal.py",
    ]),
]
# installed by the notebook; numpy, pydantic and uvicorn are left to Kaggle's own versions
INSTALL = ["fastapi", "httpx", "python-dotenv", "pymupdf", "fastembed", "faiss-cpu", "rank-bm25", "pytest"]


def check_complete() -> None:
    """Fail if a project file is missing from GROUPS, so the notebook cannot drift."""
    listed = {f for _, files in GROUPS for f in files}
    needed = {
        p.relative_to(ROOT).as_posix()
        for pattern in ("app/*.py", "tests/*.py", "eval/*.py")
        for p in ROOT.glob(pattern)
        if p.stat().st_size > 0  # empty __init__.py files are created by the setup cell
    }
    missing = sorted(needed - listed)
    if missing:
        raise SystemExit(f"add these files to GROUPS in {Path(__file__).name}: {missing}")


def pinned() -> list[str]:
    pins = {}
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if "==" in line:
            name, version = line.split("==")
            pins[name.split("[")[0].lower()] = version
    return [f"{name}=={pins[name]}" if name in pins else name for name in INSTALL]


def _lines(text: str) -> list[str]:
    return text.strip("\n").splitlines(keepends=True)


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": _lines(text)}


def code(text: str, hidden: bool = False) -> dict:
    meta = {"jupyter": {"source_hidden": True}} if hidden else {}
    return {"cell_type": "code", "execution_count": None, "metadata": meta, "outputs": [], "source": _lines(text)}


INTRO = """
# Machine Learning Essentials: PDF chatbot (RAG), test notebook

This notebook runs the whole project and tests it step by step: it parses the book, builds the
search index, runs the unit tests, asks the chatbot questions of every kind (text, tables,
figures, formulas, calculations, and questions the book cannot answer) and calls the API the way
a client would.

It is multimodal: the figures are searched as pictures too (jina-clip-v1), and when a figure is one
of the best passages its picture is sent to a vision LLM with the question.

**Before you click *Run All*** (once):

1. **Turn Internet on:** right-hand panel, *Session options*, *Internet* on. Kaggle needs a
   phone-verified account for this. It is used to install packages, download the embedding models
   (67 MB for text, 0.9 GB for the pictures) and call the LLM.
2. **Add the book:** right-hand panel, *Add Input*, *Upload*, drop `Machine_Learning_Essentials.pdf`
   and create the dataset (keep it private). The notebook finds the PDF anywhere under `/kaggle/input`.
3. **Add your LLM key:** menu *Add-ons*, *Secrets*, *Add secret*, and tick the secret so this
   notebook can read it. Use one of these labels (all three have a free plan):
   * `NVIDIA_API_KEY`: NVIDIA NIM, key from https://build.nvidia.com (starts with `nvapi-`)
   * `GEMINI_API_KEY`: Google Gemini, key from https://aistudio.google.com/apikey
   * `GROQ_API_KEY`: Groq, key from https://console.groq.com/keys
4. ***Run All***. No GPU needed (CPU is enough). It takes 3 to 5 minutes, partly waiting between
   questions to stay inside the free-tier rate limit.

Without a key, steps 1 to 8 still run (parsing, index, unit tests, search, retrieval check); the
question cells then say why they cannot answer.
"""

INSTALL_CELL = """
# Pinned versions are the ones the project was tested with. If one of them has no wheel
# for this Python version, fall back to the newest versions that fit.
import subprocess
import sys

PINNED = {pinned}

def pip_install(packages):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", *packages], capture_output=True, text=True)
    return r.returncode == 0, r.stderr[-2000:]

ok, err = pip_install(PINNED)
if not ok:
    print("Pinned versions are not available here; installing the newest compatible ones.")
    ok, err = pip_install([p.split("==")[0] for p in PINNED])
if not ok:
    raise RuntimeError("pip install failed. Is Internet turned on for this notebook?\\n" + err)

from importlib.metadata import version
print("installed:", ", ".join(f"{p.split('==')[0]} {version(p.split('==')[0])}" for p in PINNED))
"""

SETTINGS_CELL = """
import glob
import os
import sys
from pathlib import Path

# --- where the project files go (on Kaggle: /kaggle/working/MultiModel_RAG_SYSTEM) ---
WORK = Path("/kaggle/working") if Path("/kaggle/working").exists() else Path.cwd()
PROJECT = WORK / "MultiModel_RAG_SYSTEM"
for folder in ["app", "eval", "tests", "data/figures", "static"]:
    (PROJECT / folder).mkdir(parents=True, exist_ok=True)
for package in ["app", "eval", "tests"]:
    (PROJECT / package / "__init__.py").touch()
os.chdir(PROJECT)
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

# --- the book: found anywhere under /kaggle/input (or set PDF_PATH yourself) ---
if not os.environ.get("PDF_PATH"):
    pdfs = sorted(glob.glob("/kaggle/input/**/*.pdf", recursive=True))
    named = [p for p in pdfs if "machine_learning_essentials" in Path(p).name.lower()]
    if not (named or pdfs):
        raise FileNotFoundError(
            "Machine_Learning_Essentials.pdf was not found under /kaggle/input. Add it with "
            "'Add Input' -> 'Upload' (see the top of this notebook), then run this cell again."
        )
    os.environ["PDF_PATH"] = (named or pdfs)[0]
print("book:", os.environ["PDF_PATH"])

# --- the LLM: its key is read from Kaggle Secrets (Add-ons -> Secrets) and never printed ---
LLM_PROVIDER = ""  # "nim", "gemini" or "groq"; empty = the first of these whose key you added
KEYS = {"nim": "NVIDIA_API_KEY", "gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}

def kaggle_secret(name):
    try:
        from kaggle_secrets import UserSecretsClient
        return UserSecretsClient().get_secret(name) or ""
    except Exception:  # not on Kaggle, or this secret is not added / not attached
        return ""

for name in KEYS.values():
    if not os.environ.get(name):
        value = kaggle_secret(name)
        if value:
            os.environ[name] = value
first_with_key = next((p for p, k in KEYS.items() if os.environ.get(k)), "gemini")
os.environ["LLM_PROVIDER"] = LLM_PROVIDER or os.environ.get("LLM_PROVIDER") or first_with_key
# os.environ["NIM_MODEL"] = "nvidia/nemotron-3-ultra-550b-a55b"   # any chat model listed on build.nvidia.com
# os.environ["GEMINI_MODEL"] = "gemini-2.5-flash"                 # if Google retires this one

# the embedding model goes to /tmp, so 67 MB are not saved with the notebook's output
os.environ.setdefault("EMBED_CACHE", "/tmp/fastembed_cache")

key_name = KEYS.get(os.environ["LLM_PROVIDER"], "GEMINI_API_KEY")
HAS_KEY = bool(os.environ.get(key_name))
print("LLM:", os.environ["LLM_PROVIDER"], "| key found" if HAS_KEY else
      f"| NO KEY: add {key_name} in Add-ons -> Secrets, or the questions cannot be answered")
"""

BUILD_CELL = """
import logging
import time
from collections import Counter

logging.basicConfig(level=logging.WARNING, force=True)

from app.config import settings
from app.indexing import build_index

t0 = time.time()
store = build_index(settings)
print(f"{len(store.chunks)} chunks in {time.time() - t0:.0f} s:", dict(Counter(c.type for c in store.chunks)))
print("saved:", sorted(p.name for p in settings.index_dir.iterdir()), "->", settings.index_dir)
print("index:", store.meta)
"""

TABLE_CELL = """
from IPython.display import Image, Markdown, display

def chunk_by_label(label):
    return next(c for c in store.chunks if c.label == label)

# a table is one chunk: caption + grid + one sentence per row
print(chunk_by_label("Table 3.5.1").text)
"""

FIGURE_CELL = """
# a figure is one chunk: caption + vision-model description + the text printed inside it
fig = chunk_by_label("Figure 7.1.1")
print(fig.text)
display(Image(filename=str(settings.figures_dir / fig.extra["image"]), width=520))
"""

FORMULA_CELL = """
# the numbered equations, rebuilt into one line each from the PDF layout
for c in store.chunks:
    if c.type == "formula":
        for label in c.extra.get("equations", []):
            number = label.split()[-1]
            line = next((x.strip() for x in c.text.splitlines() if x.rstrip().endswith(f"({number})")), "")
            print(f"{label} (page {c.printed_page}):\\n    {line}\\n")
"""

SEARCH_CELL = """
def show_search(query, k=6):
    hits = store.search(query, k=k)
    print("Q:", query)
    print(f"{'#':<3}{'sim':>6}{'bm25':>7}{'picture':>9}  {'page':<5}{'type':<8}source")
    for i, h in enumerate(hits, 1):
        c = h.chunk
        pic = f"{h.image_similarity:.3f}" if h.image_similarity is not None else "-"
        page = str(c.printed_page)
        print(f"{i:<3}{h.similarity:>6.3f}{h.bm25:>7.1f}{pic:>9}  {page:<5}{c.type:<8}{c.label or c.section}")
    best = max(h.similarity for h in hits)
    gated = best < settings.min_similarity and not any(h.forced for h in hits)
    verdict = "below the gate: 'I don't know' without calling the LLM" if gated else "goes to the LLM"
    print(f"best sim {best:.3f} -> {verdict}\\n")

show_search("Which algorithms are slow to scale to big data?")
show_search("Loan tree: income above 40k, debt ratio 0.5. Approve?")
show_search("What is the capital of France?")
"""

RETRIEVAL_CELL = """
import json
from eval.run_eval import retrieval_only

retrieval_only(json.loads(Path("eval/questions.json").read_text(encoding="utf-8")))
"""

ASK_CELL = """
import textwrap

from app.history import ChatHistory
from app.llm import LLMError, make_llm
from app.metrics import Metrics
from app.pipeline import RAGPipeline

try:
    llm = make_llm(settings)
    print("LLM:", llm.name)
    vision = getattr(llm, "vision_name", "") if settings.vision else ""
    print("Figure pictures read by:", vision or "nobody (text only)")
except LLMError as exc:
    llm = None
    print("No LLM:", exc)
    print("Only the search and the 'I don't know' gate will work below.")

pipeline = RAGPipeline(store, llm, settings, ChatHistory(settings.history_db), Metrics())

# Free tiers limit requests per minute (Gemini about 10, NVIDIA NIM about 40): ask() waits in between.
PAUSE_S = {"gemini": 12, "nim": 2}.get(settings.llm_provider, 3)
_last_llm_call = 0.0


def _figure_png(label):
    return settings.figures_dir / (label.lower().replace(" ", "-").replace(".", "-") + ".png")


def ask(question, session_id=None, show_figures=True):
    \"\"\"Run the full pipeline and print the answer, its sources and what it cost.\"\"\"
    global _last_llm_call
    wait = PAUSE_S - (time.time() - _last_llm_call)
    if llm is not None and wait > 0:
        time.sleep(wait)
    print(f"Q: {question}\\n")
    try:
        r = pipeline.ask(question, session_id)
    except LLMError as exc:
        print("   The LLM could not answer:", exc)
        return
    finally:
        _last_llm_call = time.time()

    for line in r.answer.splitlines():
        if line.startswith(" ") or not line.strip():
            print("  ", line)  # the calculator's working keeps its indentation
        else:
            print(textwrap.fill(line, 100, initial_indent="   ", subsequent_indent="   "))
    if r.images:
        print("\\n   (the LLM looked at the picture of", ", ".join(r.images) + ")")
    print("\\nSources:" if r.sources else "\\nSources: none")
    for s in r.sources:
        print(f"   - {s['label'] or s['type']} | {s['section']} | page {s['page']}")
    seconds = r.timings_ms.get("total", 0) / 1000
    if r.usage:
        cost = f"LLM {r.usage['model']}, {r.usage['input_tokens']} + {r.usage['output_tokens']} tokens"
    else:
        cost = "no LLM call"
    print(f"({seconds:.1f} s, {cost})")
    if show_figures:
        for s in r.sources:
            if s["type"] == "figure" and s["label"] and _figure_png(s["label"]).exists():
                display(Image(filename=str(_figure_png(s["label"])), width=420))
"""

EXAMPLES = [
    ("**Text:** a definition.", "What is the difference between a parameter and a hyperparameter?"),
    ("**Table:** the answer is a column of the algorithm comparison table.",
     "Which algorithms are slow to scale to big data?"),
    ("**Table, false premise:** the book says the opposite, so the answer must correct the question.",
     "Does ridge regression set weights to exactly zero?"),
    ("**Figure:** the rule exists only in the decision-tree drawing.",
     "Loan tree: income above 40k, debt ratio 0.5. Approve?"),
    ("**Figure:** a value printed inside a plot.",
     "What is the equation of the least-squares line fitted in Figure 3.2.1?"),
    ("**Formula and calculation:** the LLM picks the formula, Python does the arithmetic.",
     "What probability does the sigmoid function give for a score of z = 2?"),
    ("**Calculation from a worked example.**", "House-price model: 70 m², 5 years old. Price?"),
    ("**Not in the book, unrelated:** stopped by the similarity gate, no LLM call.",
     "What is the capital of France?"),
    ("**Not in the book, but about machine learning:** the LLM must say \"I don't know\" instead of "
     "using its own knowledge.", "What is the default learning rate of the Adam optimiser?"),
]

FOLLOWUP_CELL = """
ask("What base learners does gradient boosting typically use?", session_id="demo")
print("\\n" + "-" * 100 + "\\n")
ask("And bagging?", session_id="demo")  # short follow-up: searched together with the previous question

print("\\nstored turns in session 'demo':", len(pipeline.history.get("demo")))
"""

API_CELL = """
import warnings

with warnings.catch_warnings():  # Starlette warns that its TestClient will move to httpx2; harmless here
    warnings.simplefilter("ignore")
    from fastapi.testclient import TestClient

from app.main import create_app

api = create_app(pipeline)
with TestClient(api) as client:
    print("GET /health ->", json.dumps(client.get("/health").json(), indent=2), "\\n")

    if llm is not None:
        time.sleep(max(0, PAUSE_S - (time.time() - _last_llm_call)))
    r = client.post("/ask", json={"question": "Which activation function has an output range of -1 to 1?"})
    _last_llm_call = time.time()
    print("POST /ask ->", r.status_code)
    print(json.dumps(r.json(), indent=2, ensure_ascii=False), "\\n")

    r = client.post("/ask", json={"question": "   "})
    print("POST /ask with an empty question ->", r.status_code, r.json()["detail"], "\\n")

    print("GET /metrics ->", json.dumps(client.get("/metrics").json(), indent=2))
"""

FULL_EVAL_CELL = """
RUN_FULL_EVAL = False   # set to True to run it

if RUN_FULL_EVAL:
    !{sys.executable} -m eval.run_eval --delay {PAUSE_S}
    display(Markdown(Path("eval/results.md").read_text(encoding="utf-8")))
else:
    print("Skipped. Set RUN_FULL_EVAL = True and run this cell again.")
"""


def build() -> dict:
    check_complete()
    cells = [
        md(INTRO),
        md("## 1. Install the packages"),
        code(INSTALL_CELL.replace("{pinned}", json.dumps(pinned()))),
        md("## 2. Settings: where the book and the LLM key are\n\n"
           "Stops with a clear message if the PDF is not attached. The key is read from Kaggle Secrets "
           "and is never printed."),
        code(SETTINGS_CELL),
        md("## 3. The project files\n\n"
           "Each cell below writes one file of the project with `%%writefile`. They are the same files as "
           "in the repository, so this notebook needs no access to GitHub. You do not need to read them "
           "to run the tests (they may show collapsed: click one to see its code)."),
    ]
    for heading, files in GROUPS:
        cells.append(md(f"### {heading}"))
        for rel in files:
            body = (ROOT / rel).read_text(encoding="utf-8")
            cells.append(code(f"%%writefile {rel}\n{body}", hidden=True))
    cells += [
        md("## 4. Unit tests\n\n"
           "No key needed: the LLM is replaced by a fake one. Tests marked as needing the PDF use the real book."),
        code("!PYTHONWARNINGS=ignore::DeprecationWarning {sys.executable} -m pytest "
             "-p no:cacheprovider -p no:warnings"),
        md("## 5. Build the index\n\n"
           "PDF → text blocks, tables, figures and formulas → chunks → embeddings (`bge-small`, on CPU) → "
           "FAISS index, plus a BM25 keyword index. The 18 figure pictures are embedded too (`jina-clip-v1`, "
           "a text-image model). The first run downloads the embedding models (67 MB + 0.9 GB)."),
        code(BUILD_CELL),
        md("## 6. Look inside: what the parser made of a table, a figure and the formulas"),
        code(TABLE_CELL),
        code(FIGURE_CELL),
        code(FORMULA_CELL),
        md("## 7. Search only (no LLM)\n\n"
           "Hybrid search: FAISS (meaning), BM25 (exact words) and the figure pictures (`picture` = "
           "similarity between the question and the drawing) merged with reciprocal rank fusion. "
           "`sim` is the cosine similarity used by the \"I don't know\" gate: when the best `sim` is below "
           "0.50 and no table or figure is named, the answer is \"I don't know\" without calling the LLM."),
        code(SEARCH_CELL),
        md("## 8. Retrieval check on the 35 test questions\n\n"
           "For each test question: is a page that holds the answer among the 6 passages sent to the LLM? "
           "`GATED` marks questions that get \"I don't know\" without the LLM "
           "(expected for N1, the capital of France)."),
        code(RETRIEVAL_CELL),
        md("## 9. Ask the chatbot\n\n"
           "`ask()` runs the full pipeline: search → \"I don't know\" gate → LLM (JSON reply; a vision "
           "model also gets the picture of a figure that is one of the best passages) → Python "
           "calculator → sources. Needs the key from step 2."),
        code(ASK_CELL),
    ]
    for note, question in EXAMPLES:
        cells += [md(note), code(f"ask({json.dumps(question, ensure_ascii=False)})")]
    cells += [
        md("## 10. Follow-up questions (chat history)\n\n"
           "With a `session_id`, a short follow-up is searched together with the previous question."),
        code(FOLLOWUP_CELL),
        md("## 11. The API, called the way a client calls it\n\n"
           "FastAPI's `TestClient` sends real HTTP requests to the app inside this notebook, so no server or "
           "port is needed. `POST /ask` returns the required format `{\"answer\", \"sources\"}`; an empty "
           "question gets `422`."),
        code(API_CELL),
        md("## 12. Your own question\n\nChange the text and run the cell."),
        code('ask("What does the k-means++ initialisation do?")'),
        md("## 13. Optional: the full evaluation (all 35 test questions through the LLM)\n\n"
           "About 35 LLM calls: roughly 8 minutes on the Gemini free tier, less with NVIDIA NIM or Groq. "
           "Writes `eval/results.json` and `eval/results.md` (download them from the *Output* panel). If the "
           "provider says the quota is used up, try again later or add another provider's key."),
        code(FULL_EVAL_CELL),
    ]
    for i, cell in enumerate(cells):  # nbformat 4.5 requires a unique id per cell
        cell["id"] = f"cell-{i:02d}"
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
            "kaggle": {"accelerator": "none", "isInternetEnabled": True, "isGpuEnabled": False,
                       "language": "python", "sourceType": "notebook", "dataSources": []},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    nb = build()
    OUT.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(nb['cells'])} cells")


if __name__ == "__main__":
    main()
