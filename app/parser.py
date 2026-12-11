"""Read the whole PDF into an ordered list of blocks, tables and figures.

Every block keeps its PDF page (1-48) and the section it belongs to. The page number
printed in the book is a different one (the cover, preface and contents come first, so
PDF page 18 is printed page 14): it is read from the PDF's page labels, and answers cite
it, as in "3.5 Regularisation, page 14".

What we recognise, from fonts and positions (checked page by page with
scripts/inspect_pages.py):

* chapter titles  - bold, > 20 pt ("7  Trees, Ensembles and ...")
* section titles  - bold, ~14 pt ("7.1 Decision Trees", "Chapter Summary", "Exercises")
* definitions     - "Definition 7.1.1 (...)." boxes
* worked examples - "Worked Example: ..." title + the boxed text under it
* key ideas       - "Key Idea ..." boxes
* equations       - display maths with a number "(4.1.1)" on the right; fractions are
                    rebuilt from the position of the fraction bar
* tables, figures - see tables.py and figures.py
* running heads and page numbers are dropped.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.figures import Figure, detect_figures
from app.tables import Table, extract_tables
from app.text import join_wrapped, set_vocabulary


class PDFReadError(RuntimeError):
    """The PDF is missing, encrypted, damaged or has no text."""


EQ_NUMBER = re.compile(r"^\(([0-9A]+\.\d+\.\d+)\)$")
SECTION_TITLE = re.compile(r"^((?:\d+|[A-Z])\.\d+)\s+(.+)$")
CHAPTER_TITLE = re.compile(r"^(\d+|[A-Z])\s+(.+)$")
DEFINITION = re.compile(r"^Definition\s+([0-9A]+\.\d+\.\d+)")
SUPERSCRIPT_DIGITS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
FOOTER_TOP = 675.0
HEADER_BOTTOM = 40.0


@dataclass
class Block:
    page: int
    kind: str  # paragraph | definition | worked_example | key_idea | equation | summary | exercises | table | figure
    text: str
    section: str = ""
    chapter: str = ""
    label: str = ""  # "Definition 3.5.1", "Equation 4.1.1", "Table 3.5.1", ...
    y0: float = 0.0
    x0: float = 0.0
    equations: list[str] = field(default_factory=list)  # equation labels merged into this block
    table: Table | None = None
    figure: Figure | None = None


@dataclass
class Document:
    blocks: list[Block]
    tables: list[Table]
    figures: list[Figure]
    page_count: int
    path: Path
    # the page number printed in the book for each PDF page: page_labels[0] is PDF page 1
    page_labels: list[str] = field(default_factory=list)


def printed_page_label(labels: list[str], pdf_page: int) -> str:
    """'14' for PDF page 18, 'ii' in the preface; the PDF page itself when the PDF has no labels."""
    if 1 <= pdf_page <= len(labels) and labels[pdf_page - 1].strip():
        return labels[pdf_page - 1].strip()
    return str(pdf_page)


# --------------------------------------------------------------------------- open


def open_pdf(path: Path) -> pymupdf.Document:
    path = Path(path)
    if not path.exists():
        raise PDFReadError(f"PDF not found: {path}")
    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # pymupdf raises several types for broken files
        raise PDFReadError(f"Cannot open {path.name}: {exc}") from exc
    if not doc.is_pdf:
        raise PDFReadError(f"{path.name} is not a PDF file")
    if doc.needs_pass:
        raise PDFReadError(f"{path.name} is password-protected")
    if doc.page_count == 0:
        raise PDFReadError(f"{path.name} has no pages")
    if not any(page.get_text().strip() for page in doc):
        raise PDFReadError(f"{path.name} has no text layer (scanned PDF?); OCR is not supported")
    return doc


# --------------------------------------------------------------------------- text helpers


def _span_text(spans: list[dict], body_size: float) -> str:
    """Join spans, writing small raised spans as superscripts (m², R², e^(−z))."""
    out, sup = [], []

    def flush():
        if sup:
            s = "".join(sup).strip()
            out.append(s.translate(SUPERSCRIPT_DIGITS) if s.isdigit() else f"^({s})")
            sup.clear()

    for s in spans:
        is_sup = (s["flags"] & 1) and s["size"] < 0.86 * body_size and s["text"].strip()
        if is_sup:
            sup.append(s["text"])
        else:
            flush()
            out.append(s["text"])
    flush()
    return "".join(out)


def _block_info(block: dict) -> dict | None:
    spans = [s for line in block["lines"] for s in line["spans"]]
    if not any(s["text"].strip() for s in spans):
        return None
    sizes = [s["size"] for s in spans if s["text"].strip()]
    body_size = statistics.median(sizes)
    text = ""
    for line in block["lines"]:
        text = join_wrapped(text, _span_text(line["spans"], body_size))
    return {
        "text": re.sub(r"\s+", " ", text).strip(),
        "bbox": tuple(block["bbox"]),
        "max_size": max(sizes),
        "bold_start": "Bold" in next(s["font"] for s in spans if s["text"].strip()),
        "spans": spans,
    }


def _text_blocks(page: pymupdf.Page) -> list[dict]:
    blocks = page.get_text("dict")["blocks"]
    return [info for b in blocks if b["type"] == 0 and (info := _block_info(b))]


# --------------------------------------------------------------------------- equations


def _linearise_equation(page: pymupdf.Page, spans: list[dict], number_y: float) -> str:
    """Rebuild display maths as one line: fractions become (numerator) / (denominator)."""
    bars = [
        d["rect"]
        for d in page.get_drawings()
        if d["rect"].height < 1.5 and 3 < d["rect"].width < 300 and abs(d["rect"].y0 - number_y) < 12
    ]
    body_size = statistics.median(s["size"] for s in spans)

    def group_text(group: list[dict]) -> str:
        group = sorted(group, key=lambda s: s["bbox"][0])
        return re.sub(r"\s+", " ", _span_text(group, body_size)).strip()

    if not bars:
        return group_text(spans)
    bar = bars[0]
    left, num, den, right = [], [], [], []
    for s in spans:
        cx = (s["bbox"][0] + s["bbox"][2]) / 2
        if bar.x0 - 1 <= cx <= bar.x1 + 1:
            (num if s["origin"][1] < bar.y0 else den).append(s)
        else:
            (left if cx < bar.x0 else right).append(s)

    def wrap(t: str) -> str:
        return t if re.fullmatch(r"[\w.]+", t) else f"({t})"

    frac = f"{wrap(group_text(num))} / {wrap(group_text(den))}"
    return " ".join(p for p in (group_text(left), frac, group_text(right)) if p)


def _equations(page: pymupdf.Page, blocks: list[dict]) -> list[tuple[str, str, float, list[dict]]]:
    """Find numbered display equations: (label, linear text, y, blocks used)."""
    found = []
    for b in blocks:
        for s in b["spans"]:
            m = EQ_NUMBER.match(s["text"].strip())
            if not m:
                continue
            y = s["origin"][1]
            zone = [c for c in blocks if c["bbox"][1] < y + 12 and c["bbox"][3] > y - 16]
            spans = [
                t
                for c in zone
                for t in c["spans"]
                if t["text"].strip() and not EQ_NUMBER.match(t["text"].strip())
            ]
            text = _linearise_equation(page, spans, y).rstrip(" .")
            found.append((f"Equation {m.group(1)}", f"{text}   ({m.group(1)})", y, zone))
    return found


# --------------------------------------------------------------------------- main


def _is_contents_page(blocks: list[dict]) -> bool:
    leaders = sum(". . ." in b["text"] for b in blocks)
    return leaders >= 5


def _classify(b: dict, body_x0: float) -> tuple[str, str]:
    text = b["text"]
    if m := DEFINITION.match(text):
        return "definition", f"Definition {m.group(1)}"
    if text.startswith("Worked Example:"):
        return "worked_example", text.split(".")[0].strip()
    if text.startswith("Key Idea"):
        return "key_idea", "Key Idea"
    if b["bold_start"] and b["bbox"][0] > body_x0 + 5:  # other boxed notes ("Avoid data leakage")
        return "key_idea", ""
    return "paragraph", ""


def parse_pdf(path: Path) -> Document:
    doc = open_pdf(path)
    set_vocabulary("\n".join(page.get_text() for page in doc))
    blocks: list[Block] = []
    tables: list[Table] = []
    figures: list[Figure] = []
    chapter, section, chapter_no, pending_no = "", "", "", ""
    section_titles: dict[str, str] = {}  # "3.4" -> "3.4 The Bias–Variance Trade-off"

    for page_no, page in enumerate(doc, start=1):
        if page_no == 1:
            continue  # cover
        tb = [
            b
            for b in _text_blocks(page)
            if b["bbox"][3] > HEADER_BOTTOM and not (b["bbox"][1] > FOOTER_TOP and len(b["text"]) < 6)
        ]
        if _is_contents_page(tb):
            continue

        page_tables = extract_tables(page, page_no, tb)
        page_figures = detect_figures(page, page_no, tb)
        equations = _equations(page, tb)

        def in_rect(b: dict, rect) -> bool:
            r = pymupdf.Rect(rect)
            x, y = (b["bbox"][0] + b["bbox"][2]) / 2, (b["bbox"][1] + b["bbox"][3]) / 2
            return r.contains(pymupdf.Point(x, y))

        used = set()
        for t in page_tables:
            used |= {id(b) for b in tb if in_rect(b, t.bbox)}
        for f in page_figures:
            used |= {id(b) for b in tb if in_rect(b, f.bbox) or b["bbox"] == f.caption_bbox}
        eq_blocks = {id(z) for _, _, _, zone in equations for z in zone}

        body_sizes = [b for b in tb if b["max_size"] >= 9.5 and id(b) not in used]
        body_x0 = min((b["bbox"][0] for b in body_sizes), default=47.0)

        # items in reading order (one column, so top-to-bottom is reading order)
        items: list[tuple[float, str, object]] = []
        items += [(t.bbox[1], "table", t) for t in page_tables]
        items += [(f.caption_bbox[1], "figure", f) for f in page_figures]
        items += [(y - 10, "equation", (label, text)) for label, text, y, _ in equations]
        items += [(b["bbox"][1], "text", b) for b in tb if id(b) not in used and id(b) not in eq_blocks]
        items.sort(key=lambda it: it[0])

        for y0, kind, obj in items:
            if kind == "table":
                obj.section = section
                tables.append(obj)
                blocks.append(Block(page_no, "table", "", section, chapter, obj.label, y0, table=obj))
                continue
            if kind == "figure":
                obj.section = section
                figures.append(obj)
                blocks.append(Block(page_no, "figure", "", section, chapter, obj.label, y0, figure=obj))
                continue
            if kind == "equation":
                label, text = obj
                blocks.append(Block(page_no, "equation", text, section, chapter, label, y0))
                continue

            b = obj
            text, size = b["text"], b["max_size"]
            if size > 20:  # chapter title: "7 Trees, ..." in one block, or "4" then "Linear ..."
                if re.fullmatch(r"\d+|[A-Z]", text):
                    pending_no = text
                    continue
                if pending_no:
                    text, pending_no = f"{pending_no} {text}", ""
                m = CHAPTER_TITLE.match(text)
                if m:
                    chapter_no = m.group(1)
                    kind_name = "Appendix" if chapter_no.isalpha() else "Chapter"
                    chapter = f"{kind_name} {chapter_no}: {m.group(2)}"
                    section = f"{chapter_no} {m.group(2)}"
                else:
                    chapter, section = text, text  # "Preface"
                continue
            if text in ("Chapter Summary", "Exercises") and b["bold_start"]:
                kind_word = "Summary" if text == "Chapter Summary" else "Exercises"
                section = f"{'Appendix' if chapter_no.isalpha() else 'Chapter'} {chapter_no} {kind_word}"
                continue
            if size > 12.5 and b["bold_start"]:  # section title
                if m := SECTION_TITLE.match(text):
                    section = f"{m.group(1)} {m.group(2)}"
                    section_titles[m.group(1)] = section
                else:
                    section = text
                continue

            if section.endswith("Summary"):
                kind_name, label = "summary", ""
            elif section.endswith("Exercises"):
                kind_name, label = "exercises", ""
            else:
                kind_name, label = _classify(b, body_x0)

            prev = blocks[-1] if blocks else None
            boxed = b["bbox"][0] > body_x0 + 5
            # the text of a worked-example box follows its title block: keep them together
            if prev and prev.kind == "worked_example" and boxed and prev.page == page_no and kind_name == "paragraph":
                prev.text = f"{prev.text} {text}"
                continue
            # a paragraph cut by a page break: glue the second half on
            if (
                prev
                and prev.page == page_no - 1
                and prev.kind in ("paragraph", "summary", "definition", "key_idea")
                and kind_name in ("paragraph", "summary")
                and text[:1].islower()
                and not prev.text.rstrip().endswith((".", ":", "?", "!"))
            ):
                prev.text = join_wrapped(prev.text, text)
                continue
            blocks.append(Block(page_no, kind_name, text, section, chapter, label, y0, b["bbox"][0]))

    _attach_equations(blocks)
    _fix_float_sections(blocks, section_titles)
    labels = [page.get_label() for page in doc]  # the book's own numbering: i-iv, then 1-44
    return Document(blocks, tables, figures, doc.page_count, Path(path), labels)


def _fix_float_sections(blocks: list[Block], section_titles: dict[str, str]) -> None:
    """LaTeX moves figures and tables ("floats") to where they fit, sometimes past
    the next heading: Figure 3.4.1 is printed after the 3.5 heading. Their number
    says which section they belong to, so we trust the number."""
    for b in blocks:
        item = b.table or b.figure
        if item is None:
            continue
        number = item.label.split()[1].rsplit(".", 1)[0]  # "Figure 3.4.1" -> "3.4"
        if number in section_titles:
            item.section = b.section = section_titles[number]


def _attach_equations(blocks: list[Block]) -> None:
    """An equation finishes the sentence before it ("...maps to exactly one half:"),
    so it is merged into that block and never split from its explanation."""
    out: list[Block] = []
    for b in blocks:
        if b.kind == "equation" and out and out[-1].kind not in ("table", "figure"):
            prev = out[-1]
            prev.text = f"{prev.text}\n    {b.text}"
            prev.equations.append(b.label)
            continue
        out.append(b)
    blocks[:] = out
