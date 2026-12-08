"""Turn every figure into searchable text with a vision model.

Reads the PNGs made by scripts/render_figures.py and asks a vision model
(Gemini, via its REST API) to describe each one. The result is saved to
data/figure_descriptions.json, which is committed, so the chatbot runs without
any vision model. Existing descriptions are kept unless --force is given.

    python -m scripts.render_figures
    python -m scripts.describe_figures            # needs GEMINI_API_KEY
    python -m scripts.describe_figures --force --only "Figure 7.1.1"
"""

from __future__ import annotations

import argparse
import base64
import json
import time
from pathlib import Path

import httpx

from app.config import settings
from app.parser import parse_pdf

VISION_PROMPT = """You are describing one figure from the textbook "Machine Learning Essentials".
Your description will be stored as searchable text, so that a chatbot that cannot see
the figure can still answer questions about it.

Figure: {label} (page {page}). Caption: "{caption}"

Describe ONLY what is visible in the image. Do not add facts from general knowledge.
Write plain text (no markdown headings), 100-250 words, and include:
- the kind of figure (line plot, scatter plot, contour plot, flowchart, tree, network...)
  and, if it has several panels, each panel in turn (left, middle, right);
- axes: their labels and value ranges;
- every legend entry, curve or point group, and how it behaves (rises, falls, crosses,
  peaks, flattens), with approximate values at important points;
- every printed number, label and annotation, copied exactly;
- for flowcharts and networks: every box/node and every arrow, in order, and node counts
  per layer;
- for a decision tree: every node question, the label on every branch, and then EVERY
  path from the root to a leaf written as a rule, e.g.
  "IF income above 40k = yes AND debt ratio above 0.45 = yes THEN Reject".
"""


def describe_with_gemini(png: Path, prompt: str, model: str, api_key: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png.read_bytes()).decode()}},
                    {"text": prompt},
                ],
            }
        ],
        "generationConfig": {"temperature": 0.0},
    }
    r = httpx.post(url, json=body, headers={"x-goog-api-key": api_key}, timeout=120)
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    return " ".join(p.get("text", "") for p in parts).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="replace existing descriptions")
    ap.add_argument("--only", nargs="*", help='e.g. --only "Figure 7.1.1"')
    ap.add_argument("--model", default=settings.gemini_model)
    args = ap.parse_args()

    if not settings.gemini_api_key:
        raise SystemExit("GEMINI_API_KEY is not set (see .env.example)")

    out_path = settings.figure_descriptions
    data = json.loads(out_path.read_text()) if out_path.exists() else {}
    figures_out = data.setdefault("figures", {})

    for fig in parse_pdf(settings.pdf_path).figures:
        if args.only and fig.label not in args.only:
            continue
        if fig.label in figures_out and not args.force:
            continue
        png = settings.figures_dir / f"{fig.slug}.png"
        if not png.exists():
            raise SystemExit(f"{png} missing: run `python -m scripts.render_figures` first")
        prompt = VISION_PROMPT.format(label=fig.label, page=fig.page, caption=fig.caption)
        text = describe_with_gemini(png, prompt, args.model, settings.gemini_api_key)
        figures_out[fig.label] = {
            "page": fig.page,
            "caption": fig.caption,
            "description": text,
            "model": args.model,
        }
        print(f"{fig.label}: {len(text.split())} words")
        out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        time.sleep(4)  # stay under free-tier rate limits


if __name__ == "__main__":
    main()
