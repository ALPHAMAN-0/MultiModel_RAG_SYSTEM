"""Run the test questions and grade the answers.

    python -m eval.run_eval                       # in-process pipeline
    python -m eval.run_eval --url http://localhost:8000   # through the running API
    python -m eval.run_eval --only C1 F1 --delay 0
    python -m eval.run_eval --retrieval-only      # no LLM: is the right page retrieved?

Grading is automatic and deliberately strict, then checked by hand (see TEST_REPORT.md):
* answer: every `must_include` group matches (any one phrase per group), no
  `must_not_include` phrase appears; for not-in-book questions the answer must
  start with "I don't know" and `sources` must be empty;
* sources: at least one cited page is an expected page (and the expected table or
  figure label is cited, when there is one). Pages are the numbers printed in the book,
  as the answers cite them, not PDF pages (PDF page 33 is printed page 29);
* retrieval: an expected page is among the retrieved passages (shows whether a
  wrong answer is a search miss or an LLM miss).
"""

from __future__ import annotations

import argparse
import json
import logging
import time
import unicodedata
from pathlib import Path

import httpx

HERE = Path(__file__).parent


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return text.replace("−", "-").replace("’", "'").replace("–", "-")


def grade(q: dict, answer: str, sources: list[dict], retrieved_pages: list[int] | None) -> dict:
    a = norm(answer)
    is_idk = a.startswith("i don't know")
    banned = [p for p in q["must_not_include"] if norm(p) in a]
    if q["expect_idk"]:
        answer_ok = is_idk and not sources and not banned
        missing = [] if is_idk else ["should say I don't know"]
    else:
        missing = [g for g in q["must_include"] if not any(norm(p) in a for p in g)]
        answer_ok = not is_idk and not missing and not banned
    pages = [s["page"] for s in sources]
    labels = [s["label"] for s in sources]
    if q["expect_idk"]:
        source_ok = not sources
    else:
        source_ok = any(p in q["expected_pages"] for p in pages) and (
            not q["expected_label"] or q["expected_label"] in labels
        )
    retrieval_ok = None
    if retrieved_pages is not None and q["expected_pages"]:
        retrieval_ok = any(p in q["expected_pages"] for p in retrieved_pages)
    return {
        "answer_ok": answer_ok,
        "source_ok": source_ok,
        "retrieval_ok": retrieval_ok,
        "missing": missing,
        "banned_found": banned,
    }


_PIPELINE = None


def ask_local(question: str):
    global _PIPELINE
    if _PIPELINE is None:  # heavy imports only when evaluating in-process
        from app.config import settings
        from app.indexing import load_or_build
        from app.llm import make_llm
        from app.pipeline import RAGPipeline

        _PIPELINE = RAGPipeline(load_or_build(settings), make_llm(settings), settings)
    r = _PIPELINE.ask(question)
    return r.answer, r.sources, [h.chunk.printed_page for h in r.hits], r.timings_ms, {**r.usage, "pictures": r.images}


def ask_http(url: str, question: str):
    r = httpx.post(f"{url.rstrip('/')}/chat", json={"question": question}, timeout=180)
    r.raise_for_status()
    body = r.json()
    usage = {**body.get("usage", {}), "pictures": body.get("images_read", [])}
    return body["answer"], body["sources"], None, body.get("timings_ms", {}), usage


def retrieval_only(questions: list[dict]) -> None:
    from app.config import settings
    from app.indexing import load_or_build

    store = load_or_build(settings)
    hits_at_k = 0
    for q in questions:
        hits = store.search(q["question"], k=settings.top_k)
        pages = [h.chunk.printed_page for h in hits]
        best = max(h.similarity for h in hits)
        ok = any(p in q["expected_pages"] for p in pages) if q["expected_pages"] else None
        hits_at_k += bool(ok)
        gate = "GATED" if best < settings.min_similarity else ""
        print(f"{q['id']:<4} best_sim={best:.3f} {gate:<5} hit={ok} pages={pages}")
    answerable = sum(1 for q in questions if q["expected_pages"])
    print(f"\nexpected page in top-{settings.top_k}: {hits_at_k}/{answerable}")


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="evaluate a running API instead of the in-process pipeline")
    ap.add_argument("--only", nargs="*", help="question ids")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between questions (free-tier rate limits)")
    ap.add_argument("--retrieval-only", action="store_true")
    ap.add_argument("--out", type=Path, default=HERE / "results.json")
    args = ap.parse_args()

    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    if args.only:
        questions = [q for q in questions if q["id"] in args.only]
    if args.retrieval_only:
        retrieval_only(questions)
        return

    results = []
    for i, q in enumerate(questions):
        if i and args.delay:
            time.sleep(args.delay)
        t0 = time.perf_counter()
        try:
            if args.url:
                answer, sources, retrieved, timings, usage = ask_http(args.url, q["question"])
            else:
                answer, sources, retrieved, timings, usage = ask_local(q["question"])
            error = None
        except Exception as exc:  # record and carry on: one failure must not stop the run
            answer, sources, retrieved, timings, usage, error = "", [], None, {}, {}, f"{type(exc).__name__}: {exc}"
        g = grade(q, answer, sources, retrieved) if not error else {
            "answer_ok": False, "source_ok": False, "retrieval_ok": None, "missing": [], "banned_found": []}
        row = {
            "id": q["id"],
            "category": q["category"],
            "question": q["question"],
            "expected_answer": q["expected_answer"],
            "answer": answer,
            "sources": sources,
            "retrieved_pages": retrieved,
            **g,
            "error": error,
            "seconds": round(time.perf_counter() - t0, 2),
            "timings_ms": timings,
            "usage": usage,
        }
        results.append(row)
        mark = "PASS" if g["answer_ok"] else "FAIL"
        seen = ",".join(usage.get("pictures") or []) if usage else ""
        print(f"[{mark}] {q['id']:<4} src={'ok' if g['source_ok'] else 'X'} {row['seconds']:>5}s  {q['question'][:70]}"
              + (f"  [picture: {seen}]" if seen else ""))
        if error:
            print(f"       error: {error}")
        elif not g["answer_ok"]:
            print(f"       got: {answer[:200]!r}")

    summary: dict[str, dict] = {}
    for r in results:
        s = summary.setdefault(r["category"], {"questions": 0, "answer_ok": 0, "source_ok": 0})
        s["questions"] += 1
        s["answer_ok"] += r["answer_ok"]
        s["source_ok"] += r["source_ok"]
    total = {k: sum(s[k] for s in summary.values()) for k in ("questions", "answer_ok", "source_ok")}
    summary["total"] = total
    args.out.write_text(
        json.dumps({"summary": summary, "results": results}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    table = ["| category | questions | correct answer | correct source |", "|---|---|---|---|"]
    table += [f"| {cat} | {s['questions']} | {s['answer_ok']} | {s['source_ok']} |" for cat, s in summary.items()]
    print("\n" + "\n".join(table))

    md = ["# Evaluation results", "", f"Generated by `python -m eval.run_eval` on {time.strftime('%Y-%m-%d %H:%M')}.",
          "", *table, "",
          "| id | answer | source | time (s) | picture read | question | answer given (shortened) |",
          "|---|---|---|---|---|---|---|"]
    for r in results:
        given = (r["error"] or r["answer"]).replace("\n", " ").replace("|", "\\|")[:220]
        pictures = ", ".join(r["usage"].get("pictures") or []) or "-"
        md.append(f"| {r['id']} | {'✅' if r['answer_ok'] else '❌'} | {'✅' if r['source_ok'] else '❌'} | "
                  f"{r['seconds']} | {pictures} | {r['question']} | {given} |")
    args.out.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nsaved {args.out} and {args.out.with_suffix('.md')}")


if __name__ == "__main__":
    main()
