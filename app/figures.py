"""Figure detection, rendering and descriptions.

The figures in this book are vector drawings (matplotlib plots and TikZ diagrams),
not embedded images, so `page.get_images()` finds nothing. Instead:

* every caption starts with "Figure X.Y.Z." and sits *below* its figure;
* text inside a figure is small (<= 9 pt: tick labels, legends, tree nodes),
  while body text is ~10 pt.

So the figure is everything between the caption and the nearest body-text block
above it. We render that rectangle to a PNG (for the vision model and the web
page) and keep the small text found inside it ("text inside the figure"), which
already holds facts such as "Fit: y = 1.91x + 3.43" or "AUC=0.95".
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

FIGURE_CAPTION = re.compile(r"^Figure\s+([0-9A]+\.\d+\.\d+)\.\s*(.*)", re.S)
HEADER_BOTTOM = 40.0  # running head ("12 CHAPTER 3 ...") lives above this line
BODY_FONT_SIZE = 9.5  # body text is ~10 pt, text inside figures <= 9 pt


@dataclass
class Figure:
    label: str  # "Figure 7.1.1"
    caption: str
    page: int
    bbox: tuple[float, float, float, float]  # the drawing, without the caption
    inner_text: str = ""  # small text found inside the drawing
    description: str = ""  # vision-model description (data/figure_descriptions.json)
    section: str = ""
    caption_bbox: tuple[float, float, float, float] = (0, 0, 0, 0)

    @property
    def slug(self) -> str:
        return self.label.lower().replace(" ", "-").replace(".", "-")  # figure-7-1-1


def is_figure_text(block: dict) -> bool:
    return block["max_size"] < BODY_FONT_SIZE and not block["text"].startswith(
        ("Worked Example", "Table ", "Figure ")
    )


def detect_figures(page: pymupdf.Page, page_no: int, text_blocks: list[dict]) -> list[Figure]:
    figures = []
    for cap in text_blocks:
        m = FIGURE_CAPTION.match(cap["text"])
        if not m:
            continue
        cap_top = cap["bbox"][1]
        above = sorted(
            (b for b in text_blocks if b["bbox"][3] <= cap_top + 1 and b["bbox"][1] >= HEADER_BOTTOM),
            key=lambda b: -b["bbox"][3],
        )
        top = HEADER_BOTTOM
        inside = []
        for b in above:  # walk upwards until we meet body text
            if is_figure_text(b):
                inside.append(b)
            else:
                top = b["bbox"][3]
                break

        region = pymupdf.Rect(page.rect.x0 + 30, top + 1, page.rect.x1 - 30, cap_top - 1)
        drawn = pymupdf.Rect()
        for d in page.get_drawings():
            r = d["rect"]
            # a drawing that starts above the region belongs to the box above (a shaded definition)
            if r.intersects(region) and r.y0 >= region.y0 - 1 and r.width < page.rect.width - 60:
                drawn |= r & region
        for b in inside:
            drawn |= pymupdf.Rect(b["bbox"])
        bbox = (drawn if not drawn.is_empty else region) + (-4, -4, 4, 4)
        bbox.y0 = max(bbox.y0, top + 2)  # the margin must not reach into the text line above

        # reading order for the inner text: top-to-bottom, then left-to-right
        inside.sort(key=lambda b: (round(b["bbox"][1] / 6), b["bbox"][0]))
        figures.append(
            Figure(
                label=f"Figure {m.group(1)}",
                caption=" ".join(m.group(2).split()),
                page=page_no,
                bbox=tuple(bbox & page.rect),
                inner_text=" | ".join(b["text"] for b in inside),
                caption_bbox=tuple(cap["bbox"]),
            )
        )
    return figures


def render_figure(doc: pymupdf.Document, fig: Figure, out_dir: Path, zoom: float = 3.0) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{fig.slug}.png"
    page = doc[fig.page - 1]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=pymupdf.Rect(fig.bbox))
    pix.save(path)
    return path


def load_descriptions(path: Path) -> dict[str, dict]:
    """{"Figure 7.1.1": {"description": "...", "model": "..."}, ...}; empty if missing."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("figures", data) if isinstance(data, dict) else {}
