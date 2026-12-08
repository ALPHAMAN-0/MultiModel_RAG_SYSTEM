"""Render every figure of the book to data/figures/<figure-x-y-z>.png.

The figures are vector drawings, so we cut each one out of its page (the area
between the caption and the text above it, see app/figures.py) and rasterise it.
The PNGs feed the vision model (scripts/describe_figures.py) and the web page.

    python -m scripts.render_figures
"""

from __future__ import annotations

import argparse
from pathlib import Path

from app.config import settings
from app.figures import render_figure
from app.parser import open_pdf, parse_pdf


def render_all(pdf: Path, out_dir: Path, zoom: float = 3.0) -> list[Path]:
    doc = parse_pdf(pdf)
    pdf_doc = open_pdf(pdf)
    return [render_figure(pdf_doc, f, out_dir, zoom) for f in doc.figures]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=Path, default=settings.pdf_path)
    ap.add_argument("--out", type=Path, default=settings.figures_dir)
    ap.add_argument("--zoom", type=float, default=3.0, help="3.0 = 216 dpi")
    args = ap.parse_args()
    for path in render_all(args.pdf, args.out, args.zoom):
        print(path)


if __name__ == "__main__":
    main()
