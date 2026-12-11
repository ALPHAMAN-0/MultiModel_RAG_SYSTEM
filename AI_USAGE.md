# How I used AI

## Tools

* **Claude Code** (model: Claude Opus 5.5) in the terminal, with the **ECC plugin**. I gave it the
  task PDF and asked it to solve the task with the ECC agents and skills:
  * skill `fastapi-patterns` (app factory, lifespan, dependency injection for tests);
  * review agents `rag-pipeline-reviewer`, `fastapi-reviewer` and `security-reviewer`, each run
    once on the finished code;
  * a separate Claude agent that built the web page (`static/`) and tested it in a headless browser.
* **Claude's vision** (inside Claude Code) to write the 18 figure descriptions in
  `data/figure_descriptions.json`, by looking at the PNGs rendered from the PDF.
  `scripts/describe_figures.py` does the same with Gemini's vision model, using the same prompt.
* **Claude Code as a teacher**: it explained how the application works, and traced real questions
  through every step for me (search, the "I don't know" gate, the LLM's JSON reply, the Python
  calculator, the sources).
* The chatbot itself uses **NVIDIA NIM** (`nvidia/nemotron-3-ultra-550b-a55b`) to answer; Gemini 2.5
  Flash and Groq Llama 3.3 70B also work. The evaluation in TEST_REPORT.md was run with NVIDIA NIM.
* For the multimodal part the chatbot also uses **jina-clip-v1** (local text-image embeddings, for
  picture search) and a vision LLM (`nvidia/nemotron-3.5-super-vl-120b-a12b` on NIM, or Gemini itself).
* Claude Code also wrote the first draft of this file, from the history of my sessions.

## What the AI wrote

Claude Code wrote almost all of the code and the first drafts of the four documents: the PDF
parser, table repair, figure detection, chunker, search, prompt, calculator, API, tests, evaluation
questions, web page and the Kaggle notebook. The design came from going through the PDF page by page
with the AI. It looked at what PyMuPDF extracts, found the problems (tables broken into rows, figure
labels mixed into paragraphs, split fractions, floats printed in the wrong section) and fixed them
one at a time, checking each fix on the real pages.

The multimodal part was added later, also by Claude Code, after I asked for "full multimodal RAG":
picture search with jina-clip-v1, sending figure pictures to a vision LLM, and the fallback to text
(`app/images.py` and changes in `store.py`, `llm.py`, `pipeline.py`). It compared three image models
and tuned the fusion weight on the test questions before choosing (TEST_REPORT.md).

## What I did myself

My part was planning, deciding, testing and checking, not typing the code:

* **I started from a plan.** Before any code, I gave Claude Code a repository layout, file by file,
  with the job of each file (parser, tables, figures, chunker, store, prompts, calculator, pipeline)
  and where each bonus part goes (Docker, chat history, streaming, web page, figure PNGs, cost
  tracking), together with the task.
* **I chose the LLM.** I decided to use NVIDIA NIM, created the key on build.nvidia.com and set it up
  in `.env` (never committed). The evaluation runs on it.
* **I asked for a Kaggle notebook**, so the whole project can be tested in one place without any
  setup, and asked for a check of the finished project against every point of the task PDF. That
  check found what was still missing.
* **I made sure I understand it.** I ran the application and had each step explained on real
  questions (the house price, the loan tree, the capital of France): which chunks the search finds
  and why, why the gate stops off-topic questions without an LLM call, why the LLM writes
  `{{price}}` instead of a number, and how `S2` becomes a section and page in the sources.
* **I asked whether it was really multimodal.** It was only partly (the figures were turned into
  text), so I asked for full multimodal RAG. It was built on a separate branch, so the working
  version stayed safe until the new one was tested.
* I also looked into hosting the chatbot online for free (Hugging Face).

## One AI idea I did not use

The RAG review agent suggested a hard "out-of-vocabulary" gate: if a distinctive word in the
question appears nowhere in the book, answer "I don't know" without asking the LLM. It named
"Adam", "silhouette" and "dropout" as words this would catch. A quick count in the index showed
that all three *are* in the book (3, 3 and 2 times): the book mentions them but does not give the
fact the test question asks for, so the gate would not have caught those questions at all. And it
would refuse good questions asked in other words: "What is L1 regularisation?" (the book only says
"lasso"; "L1" appears 0 times) or "kNN" (the book writes "k-NN"). So it was not used: the
prompt decides, with the passages in front of it, and refusing a question the book *does* answer
would be worse than one extra LLM call.

(Another one: the FastAPI review agent suggested limiting `page` to 1–48 in the response schema.
Only `page ≥ 1` was kept. The limit would tie the API to this one PDF, and a schema violation in a
response becomes a 500 error instead of an answer.)

## One AI mistake and how it was found

The first version of the API returned **422 "field required" for every valid question**. The AI
had declared the shared dependency (`PipelineDep = Annotated[RAGPipeline, Depends(...)]`) inside
the `create_app()` function. Because the module uses `from __future__ import annotations`, FastAPI
reads the type hints as strings and resolves them from the module's globals, where `PipelineDep` did
not exist. So it treated the pipeline as a *query parameter* the client had to send. It was found
by the API test `test_ask_returns_exact_format`, which failed with 422 instead of 200. The fix was
to move the dependency to module level.

Other mistakes that the tests and reviews caught:

* The safe calculator allowed `**` with a limited exponent but no limit on the base, so an
  expression like `(((9**99)**99)**99)**9` would freeze the server for many seconds or use
  gigabytes of memory. It was found by the security review agent. Numbers are now floats, so
  this overflows at once and is reported as an error; there is a test for it.
* The parser labelled the Chapter 5 exercises as "Chapter 3 Exercises" (the chapter number is a
  separate text block on even pages). It was found by checking the extracted sections page by page
  with `scripts/inspect_pages.py`.
* The web page showed a literal "null" under every answer, found by the UI agent's browser test.
* In the multimodal step, the first settings were wrong twice, and measuring showed it. An image
  weight of 0.5 pushed the right page out of first place for three more answerable questions
  (23/28 instead of 26/28 in the retrieval check), so it was tuned down to 0.2. And "send every
  figure in the top 3 to the vision model" would have sent a regression plot (Figure 3.3.1) along
  with the loan-tree question, which the search output showed. A figure now also has to match
  almost as well as the best passage.

## Final check before merging the multimodal branch

Before merging `multimodal` into `main`, I had Claude Code check the whole project against the task
PDF with three ECC review agents: `rag-pipeline-reviewer` (requirements 1-7), `fastapi-reviewer` (the
`/ask` format, error handling, Docker) and `code-reviewer` (the multimodal changes). None of them found
a blocking bug. What they found, and what was changed:

* All three found that a new Docker container keeps the `index` volume but not the figure PNGs, so
  the picture step quietly stopped working after `docker compose up --build`. The server now renders
  missing PNGs at startup. I did not take the other suggestion, a Docker volume for the PNGs, because
  rendering them again also covers a local run where someone deleted `data/figures`.
* If the 0.9 GB image model could not be downloaded, the whole index failed to load, so the optional
  picture search took text search down with it. Now picture search turns itself off with a warning.
* "What does Table 9.9.9 compare?" reached the LLM with passages about other tables. A question that
  names only labels the book does not have now gets "I don't know" without an LLM call.
* Gemini retried a failing picture request three times before falling back to text (NIM and Groq
  retry once). It now retries once too.

Not changed: for "What is the sigmoid function formula?" two figures rank above the equation chunk
(it is 4th of 6, so the LLM still sees it), and the tokens of a failed picture request are not
counted in the cost estimate.
