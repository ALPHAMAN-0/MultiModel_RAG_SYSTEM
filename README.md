# Machine Learning Essentials — PDF chatbot

A chatbot that answers questions using **only** the book `Machine_Learning_Essentials.pdf`
(48 pages). It reads the text, the 15 tables, the 18 figures and the formulas, cites the
section, page, table or figure it used, does calculations in Python, and says
"I don't know" when the book has no answer.

It is **multimodal**: a figure is found by its picture as well as by its text, and when a figure is
one of the best passages, a vision LLM is shown the picture itself together with the text.

Built with Python 3.13, FastAPI, PyMuPDF, FAISS, local embeddings (bge-small for text, jina-clip-v1
for the figure pictures) and an LLM (Gemini by default; Groq or NVIDIA NIM as alternatives; all
three have free plans).

```
POST /ask   {"question": "Loan tree: income above 40k, debt ratio 0.5. Approve?"}
→ {"answer": "No, reject. ... Debt ratio above 0.45? 0.5 is above 0.45 → Reject (Figure 7.1.1, page 33).",
   "sources": [{"section": "7.1 Decision Trees", "page": 33, "type": "figure", "label": "Figure 7.1.1"}]}
```

## How to run

You need the book PDF (it is not in the repository) and one free LLM key.

### Local

```bash
python3.13 -m venv .venv && source .venv/bin/activate     # Python 3.11-3.13
pip install -r requirements.txt

cp /path/to/Machine_Learning_Essentials.pdf data/
cp .env.example .env            # then put your key in GEMINI_API_KEY (or Groq / NVIDIA NIM, see .env.example)

python -m scripts.build_index   # ~1 min the first time (downloads the embedding models: 67 MB + 0.9 GB)
uvicorn app.main:app --port 8000
```

Open http://localhost:8000 for the web page, or http://localhost:8000/docs for the API.
If you skip `build_index`, the server builds the index itself on first start (about a minute;
the port opens when the log says `Application startup complete`).

```bash
curl -s -X POST localhost:8000/ask -H 'content-type: application/json' \
     -d '{"question": "Which algorithms are slow to scale to big data?"}'
```

### Docker

```bash
cp /path/to/Machine_Learning_Essentials.pdf data/
cp .env.example .env            # add your key
docker compose up --build       # http://localhost:8000
```

The image already holds the embedding models (about 1 GB), so the container needs internet only for the LLM.
The first start builds the index (about a minute) into the `index` volume. The figure PNGs are not in
git or in a volume: whenever they are missing, the server renders them again from the PDF at startup.

### Kaggle (nothing to install)

`notebooks/kaggle_test.ipynb` runs and tests the whole project in one notebook: unit tests, index
build, a look at a parsed table, figure and the equations, search, the retrieval check, example
questions of every kind, follow-ups, and the API through FastAPI's `TestClient`. It writes the
project files itself, so it needs no access to this repository.

1. On Kaggle: *Create*, *New Notebook*, *File*, *Import Notebook*, and upload `notebooks/kaggle_test.ipynb`.
2. Turn *Internet* on, add the PDF with *Add Input*, *Upload*, and add `GEMINI_API_KEY`,
   `NVIDIA_API_KEY` or `GROQ_API_KEY` under *Add-ons*, *Secrets*.
3. *Run All* (about 5 minutes, CPU only).

After changing the code, run `python -m scripts.make_kaggle_notebook` to rebuild the notebook.

### Tests and evaluation

```bash
pytest                              # 131 unit/API tests, no key needed (the LLM is faked)
python -m eval.run_eval --retrieval-only   # is the right page found? no key needed
python -m eval.run_eval             # the 35 test questions through the real LLM
python -m scripts.inspect_pages --pages 18 33   # what the parser extracted from a page
```

## Endpoints

| Endpoint | What it does |
|---|---|
| `POST /ask` | the required format: `{"question"}` → `{"answer", "sources"}`. Optional `session_id` for follow-ups. |
| `POST /chat` | same answer plus the matching tables/figures, the figure pictures the LLM looked at (`images_read`), the calculation steps, timing and token cost |
| `POST /ask/stream` | server-sent events (used by the web page) |
| `GET/DELETE /history/{session_id}` | chat history |
| `GET /health` | index loaded? LLM configured (and which model reads pictures)? what is wrong if not |
| `GET /metrics` | requests, latency p50/p95, tokens, estimated cost |

Errors: an empty or too-long question → `422` with a readable message; an LLM problem
(no key, quota, timeout, empty or broken reply) → `503` with the reason; a missing or unreadable
PDF → the server still starts, `/health` explains, `/ask` returns `503`; anything unexpected →
`500` with a JSON `detail` (the stream sends an `error` event instead). Without a key, clearly
off-topic questions still get "I don't know" (no LLM is needed for that); all others get `503`.

There is no login: `/history/{session_id}` and `/metrics` are open to anyone who can reach the
server. That is fine for a local demo; put it behind authentication before exposing it.

## Main choices

### Reading the PDF

I looked at what PyMuPDF extracts from every page first (`scripts/inspect_pages.py`).
Plain text extraction mixes three things together: table cells come out one per line,
figure labels (tick marks, tree nodes) land in the middle of paragraphs, and fractions are
split over lines. So the parser works with text **blocks plus their font size and position**:

* body text is ~10 pt, section titles ~14 pt, chapter titles > 20 pt, text inside figures ≤ 9 pt;
* definitions, worked examples and key ideas are recognised by their opening words and box indent;
* running heads and page numbers are dropped; a paragraph broken by a page break is joined again;
* every block remembers its PDF page and section (`3.5 Regularisation`).

### Tables

PyMuPDF's `find_tables` finds all 15 table boxes, but in this LaTeX layout a cell that wraps
onto two lines becomes an extra half-empty row, and one long header was split into two
columns. I repair the grid (`app/tables.py`): rows whose first cell is empty or continues a
hyphenated word are merged into the row above, header rows above the header rule are joined,
and empty columns are folded into their neighbour. The caption just above the table gives its
number. Each table is stored as **one chunk** with the grid in markdown **and** one line per row
(`- Kernel SVM: Interpretability = low; Needs scaling = yes; Scales to big data = slow; ...`),
so the meaning of a cell never depends on lining up columns by eye.

### Figures

The figures are vector drawings, not images, so there is nothing to "extract". Each caption
(`Figure 7.1.1. ...`) sits under its figure, so the figure is the area between the caption and
the nearest body text above it. I:

1. keep the small text printed inside that area (legend, axis labels, tree nodes) — some facts
   are only there, e.g. `Fit: ŷ = 1.91x + 3.43` in Figure 3.2.1;
2. render the area to a PNG (`scripts/render_figures.py`);
3. ask a vision model to describe it (`scripts/describe_figures.py`, prompt in that file): axes,
   curves, values, every node and arrow, and for the decision tree every root-to-leaf path as an
   IF … THEN rule;
4. store caption + description + inner text as one searchable chunk.

The descriptions are saved in `data/figure_descriptions.json` and committed, so the tool runs
without a vision model. **What I used:** the descriptions in the repository were written by
Claude (Opus 5.5) looking at the rendered PNGs inside Claude Code, using the same prompt; the
important ones (the loan tree 7.1.1, the network 8.1.1, the fitted line 3.2.1) were checked against the PDF. `describe_figures.py`
can regenerate them with Gemini's vision model (`--force`).

### Multimodal: the pictures themselves

The descriptions make figures searchable as text, but the search and the LLM would still never see
a drawing. Two more steps use the PNGs directly (`app/images.py`):

1. **Picture search.** `jina-clip-v1` has a text encoder and an image encoder trained to put a
   picture and the words that describe it close together. The 18 PNGs are embedded once (FAISS
   `image.index`); each question is embedded with the text encoder and compared with the drawings.
   I tried three free text-image models on the 7 figure questions (picture alone, no description):

   | model | right figure 1st | in top 3 | size |
   |---|---|---|---|
   | CLIP ViT-B/32 | 5/7 | 7/7 | 0.6 GB |
   | nomic-embed-vision v1.5 (quantized) | 4/7 | 6/7 | 0.2 GB |
   | **jina-clip-v1** | **6/7** | **7/7** | 0.9 GB |

   The picture ranking is a third list in the fusion, with weight 0.2 (see Search).
2. **Vision answers.** When a figure is one of the best passages (in the top 3 and its similarity
   within 0.05 of the best passage, or named in the question), its PNG is sent with the question,
   at most 2 pictures. The prompt says which image is which figure and to trust the picture if it
   disagrees with the description. On the test questions this rule sends exactly the right figure
   for each figure question. Gemini reads pictures with the same model; NIM sends those requests to
   `NIM_VISION_MODEL` (default `nvidia/nemotron-3.5-super-vl-120b-a12b`), because the text model is
   text-only; Groq stays text-only unless `GROQ_VISION_MODEL` is set. **If the picture request fails,
   the question is asked again with the text passages only**, so a vision problem never costs the
   answer. `/chat` returns `images_read` and the web page says "looked at the picture of Figure 7.1.1".

I kept the text descriptions as well: they make figures findable by the text search (much stronger
than picture search), they let text-only LLMs answer figure questions, and they are the fallback.

### Formulas

The four numbered equations are rebuilt into one line from the position of the fraction bar
(numerator above, denominator below), and small raised text becomes a superscript:
`sigmoid(z) = 1 / (1 + e^(−z))`, `P(hypothesis | evidence) = (P(evidence | hypothesis) ×
P(hypothesis)) / (P(evidence))`. An equation is merged into the sentence that introduces it, so it
is never separated from its explanation; such chunks have type `formula`.

### Chunking — and why ~1200 characters

* A table, a figure and a worked example are each **one chunk**, whatever their size.
* Other text is packed **block by block within one section**, up to ~1200 characters
  (about 250 tokens), and a new chunk starts at every page break.

Why this size: the book is made of short, self-contained units — a definition or a worked
example is 50–150 words. 250 tokens holds two to four related definitions of the same section,
so a chunk is about one idea, its embedding is not diluted, and six chunks fit easily in the
LLM prompt (~2,000 tokens of context). bge-small reads at most 512 tokens, so chunks stay well
inside that. Because I never split a block and never cross a section or page, a table, a formula
or a worked example cannot be cut in half, and every chunk cites exactly one page. I did not use
overlap: chunks end at natural boundaries, and each chunk starts with its chapter, section and page.

### Search

* **Embeddings:** `BAAI/bge-small-en-v1.5` run locally with fastembed (ONNX, no PyTorch, no key).
* **Vector store:** FAISS `IndexFlatIP` (exact cosine search). With 162 chunks an exact search
  takes microseconds; approximate indexes only matter at hundreds of thousands of vectors.
* **Keyword search:** BM25 over the same chunks, because names like "lasso", "k-NN" or
  "Table 3.5.1" must match exactly.
* **Picture search** (jina-clip-v1, see above): the 3 best figure pictures form a third ranking.
* The rankings are merged with **reciprocal rank fusion**, and a table/figure/equation named
  in the question is put first. The top 6 chunks go to the LLM.
* The picture ranking gets **weight 0.2** (a text ranking gets 1). I tuned this on the test
  questions: at 0.2 every figure question has its figure in first place (5/7 without pictures) and
  nothing else gets worse; at 0.5 three answerable questions lose their first place, and at 1.0
  figures crowd into the top 6 of 15 questions that are not about figures. A picture match is a
  weak signal: figure questions score 0.19-0.28 against the pictures, unrelated questions up to 0.25.

On the 28 answerable test questions, the right page is in the top 6 every time (28/28), with and
without picture search.

### Answering only from the book, and "I don't know"

Three layers:

1. **A table, figure or equation the book does not have:** if the question names only labels that
   are not in the book ("What does Table 9.9.9 compare?"), the answer is "I don't know. The book has
   no Table 9.9.9." without calling the LLM. Search would otherwise bring back other tables, and the
   LLM would have to notice the number does not match. A real label next to a missing one still
   goes to the LLM.
2. **Similarity gate:** if no chunk has cosine similarity ≥ 0.50 with the question (and no table
   or figure is named), the answer is "I don't know" without calling the LLM. Answerable test
   questions score 0.64–0.85; unrelated ones (capital of France) score ~0.40.
3. **Prompt rules:** many questions are *about* machine learning but not answered by *this* book
   (Adam's default learning rate). The LLM is told to use only the passages, never its own
   knowledge, to reply `"answerable": false` when a needed fact is missing, and to correct a
   false premise ("Does ridge set weights to exactly zero?" → no, only lasso does). When
   `answerable` is false the API forces the answer to start with "I don't know" and returns
   `sources: []`.

### Maths

The LLM never does arithmetic. It returns the formula from the book and each step as an
expression (`40 + 2.1*70 - 1.5*5`) and writes `{{price}}` where the number goes. `app/calculator.py`
parses each expression into a syntax tree, allows only numbers, `+ - * / ** %`, brackets,
earlier step names and `exp, log, sqrt, abs, min, max, round`, evaluates it (no `eval`), fills in
the numbers and appends the book's formula and the working:

```
Working (arithmetic done in Python, not by the LLM):
  Formula from the book: price = 40 + 2.1 × area − 1.5 × age
  price = 40 + 2.1 × 70 − 1.5 × 5 = 179.5 thousand dollars
  dollars = price × 1000 = 179,500 dollars
```

Numbers in the sentences are checked **before** the `{{...}}` are filled in. A number the LLM
wrote out itself must be an input (in the question or in a passage the answer cites) or the final
result. An intermediate result may only come through a `{{...}}`, so a sentence where the LLM did
that arithmetic itself is removed, even when its number matches one of Python's steps. (It once
wrote "two more years multiply the odds by about 0.50": 0.50 was Python's factor for *one* year,
and "0.5" was also in an unrelated passage, so an earlier, looser check let it through.) If no
sentence is left that states the result, the Python result is put first.

The prompt also asks for the book's exact rule, not a value it rounds to illustrate it: "adds 0.4
to the log-odds" gives e^(0.4 × 3) = 3.32 for three late payments, while compounding the rounded
"about 1.5" gives 1.5³ = 3.375.

If a step cannot be computed (a bad expression, or a name that was never defined), the answer
says so and gives **no number**, instead of a sentence with a hole in it. If the LLM cites no valid
passage, the sources are the retrieved table or figure the answer names (or the page it names),
and the server logs a warning.

### LLM

Gemini 2.5 Flash through its REST API (free plan), temperature 0, JSON output. Groq
(Llama 3.3 70B) works too: set `LLM_PROVIDER=groq`. If a model name is retired, set
`GEMINI_MODEL` / `GROQ_MODEL` in `.env`. Calls are retried on 429, 5xx and timeouts.

**NVIDIA NIM:** set `LLM_PROVIDER=nim` and `NVIDIA_API_KEY` (free key from build.nvidia.com,
about 40 requests a minute). The default model is `nvidia/nemotron-3-ultra-550b-a55b`; any chat
model of the catalog works through `NIM_MODEL`, and `NIM_BASE_URL` points to a self-hosted NIM
instead. Thinking is switched off (`enable_thinking: false`) so the reply is the answer only, and
any reasoning a model returns anyway (`reasoning_content` or `<think>` tags) is ignored. JSON mode
is not requested, because the hosted models do not document `response_format`; the prompt asks
for JSON and the pipeline extracts it from the reply.

**Pictures:** Gemini 2.5 Flash reads images itself. With NIM, a request that carries figure pictures
goes to `nvidia/nemotron-3.5-super-vl-120b-a12b` (any vision model of the catalog works through
`NIM_VISION_MODEL`), in the OpenAI format (`image_url` with a `data:image/png;base64,...` URL). A failed
picture request is retried once, not three times, and then the answer is made from text only.
`VISION=off` never sends pictures.

### Bonus parts

Docker, chat history (SQLite, follow-ups like "and lasso?" are searched together with the
previous question), streaming (server-sent events), a web page that shows the matching table or
figure next to the answer, and cost/speed tracking (`/metrics`, and per answer in `/chat`).

## What does not work well yet

* **The parser is tuned to this book's layout.** Font-size thresholds, "caption under figure" and
  the table repair rules match this LaTeX book. Another PDF would need checking with
  `inspect_pages.py`; a scanned PDF (no text layer) is rejected, there is no OCR.
* **The vision answers are not evaluated against the live API yet.** On 11 December NVIDIA's hosted
  API answered every request with a picture (all four vision models I tried) with `503 content safety
  screening is temporarily unavailable`, while text requests worked. The fallback to text works and is
  what the evaluation measured; the picture requests themselves are covered by unit tests only.
* **Picture search is a weak signal.** It improves the ranking of figures, but its scores overlap
  with unrelated questions, so it cannot decide on its own (weight 0.2). jina-clip-v1 adds a 0.9 GB
  download and about 1 GB of memory; `IMAGE_EMBED_MODEL=none` switches picture search off. If the
  model cannot be loaded (no internet for the download), picture search turns itself off with a
  warning and text search still works.
* **Figure descriptions are only as good as the vision model.** Values read off plots are
  approximate ("about 0.6 at 0.07"). A new PDF needs a vision key to describe its figures;
  without one only the caption and the text inside the figure are searchable.
* **In-domain "I don't know" depends on the LLM.** The similarity gate only catches clearly
  unrelated questions; for ML questions the book does not answer, we rely on the prompt.
* **Partly answerable questions** (one half in the book, one half not) can be answered too fully
  or refused completely.
* **Calculations:** the arithmetic is exact, but the LLM still chooses the formula and the
  numbers. A wrong choice gives a wrong (but correctly computed) result; the working is shown so
  this can be spotted. When a question leaves a number out because it is in a book example it
  refers to ("the fraud model"), the LLM often does not connect the two and refuses that part
  (test C3: right in 2 of 5 tries even with a prompt rule about exercises). Sentences with numbers
  the LLM worked out itself are removed, which often removes a correct explanation too ("FP = 300
  − 95 = 205"); the Python result is always kept, and the working shows every step.
* **Only calculations are checked for invented numbers.** If the LLM does arithmetic in a
  non-calculation answer (`calculation: null`), nothing in the code catches it.
* **Inline maths** (inside sentences) is kept as plain text; only numbered display equations are
  rebuilt. A rare word joined at a line break keeps the wrong form ("seventyfive" in one caption).
* **Follow-up questions** are handled by a simple rule (a short question is searched together
  with the previous one), not by an LLM query rewrite.
* **Streaming** sends the stages, the passages found and then the answer in pieces; it is not
  token-by-token, because the reply is JSON that must be checked and calculated first.
* **Free-tier limits:** Gemini's free plan allows only a few requests per minute, so the
  evaluation waits between questions.

## Repository

```
app/        the chatbot (see ARCHITECTURE.md for what each file does)
scripts/    inspect_pages, render_figures, describe_figures, build_index
data/       figure_descriptions.json (committed); put the PDF here (not committed)
eval/       questions.json (35 questions), run_eval.py, results.json / results.md
static/     the web page
tests/      pytest tests (API, calculator, chunker, history, LLM clients, multimodal)
```

See also `ARCHITECTURE.md`, `TEST_REPORT.md` and `AI_USAGE.md`.
