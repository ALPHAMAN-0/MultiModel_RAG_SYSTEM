"""Table extraction.

PyMuPDF's `find_tables` finds every table box in this book correctly, but its raw
output has two problems with the LaTeX (booktabs) layout:

1. A cell that wraps onto a second line becomes an extra, mostly empty row.
2. A long header ("Scales to big data") can be split into an extra column.

So we use `find_tables` for the box and the cell grid, then repair the grid:
merge wrapped rows back together, fold empty columns into their neighbour and
join the header rows that sit above the header rule.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pymupdf

from app.text import join_wrapped

TABLE_CAPTION = re.compile(r"^Table\s+([0-9A]+\.\d+\.\d+)\.\s*(.*)", re.S)


@dataclass
class Table:
    label: str  # "Table 3.5.1"
    caption: str  # "Ordinary, ridge and lasso regression compared."
    page: int  # 1-based PDF page
    header: list[str]
    rows: list[list[str]]
    bbox: tuple[float, float, float, float] = (0, 0, 0, 0)
    section: str = ""

    def to_markdown(self) -> str:
        def esc(cell: str) -> str:
            return cell.replace("|", "\\|")

        lines = ["| " + " | ".join(esc(h) for h in self.header) + " |"]
        lines.append("|" + "---|" * len(self.header))
        for row in self.rows:
            lines.append("| " + " | ".join(esc(c) for c in row) + " |")
        return "\n".join(lines)

    def to_row_sentences(self) -> str:
        """One line per row, 'column: value', so a row still reads correctly on its own.

        This helps both the embedding (each row's words sit next to the row name)
        and the LLM (no need to line up a value with a header 5 columns away).
        """
        out = []
        for row in self.rows:
            name = row[0] or "(row)"
            pairs = [
                f"{h or 'value'} = {c}" for h, c in zip(self.header[1:], row[1:], strict=False) if c
            ]
            out.append(f"- {name}: " + "; ".join(pairs))
        return "\n".join(out)


def _clean(cell: str | None) -> str | None:
    if cell is None:
        return None
    return re.sub(r"[ \t]+", " ", cell).strip()


def _is_continuation(row: list[str], prev: list[str]) -> bool:
    first = row[0]
    if not first:
        return True
    return prev[0].endswith(("-", "–")) and first[:1].islower()


def _header_rule_y(page: pymupdf.Page, bbox: pymupdf.Rect) -> float | None:
    """y of the rule under the header (booktabs \\midrule), if there is one."""
    width = bbox.width
    ys = sorted(
        d["rect"].y0
        for d in page.get_drawings()
        if d["rect"].height < 1.5
        and d["rect"].width > 0.6 * width
        and bbox.x0 - 15 <= d["rect"].x0 <= bbox.x1
        and bbox.y0 + 8 < d["rect"].y0 < bbox.y1 - 8
    )
    return ys[0] if ys else None


def _split_multiline_rows(rows: list[list[str]]) -> list[list[str]]:
    """A row whose cells all hold the same number of lines is really several rows."""
    out = []
    for row in rows:
        counts = {c.count("\n") + 1 for c in row if c}
        multi = [c for c in row if "\n" in c]
        if multi and len(counts - {1}) == 1:
            n = max(counts)
            parts = [c.split("\n") if c.count("\n") + 1 == n else [c] + [""] * (n - 1) for c in row]
            out.extend([[p[i].strip() for p in parts] for i in range(n)])
        else:
            out.append([c.replace("\n", " ") for c in row])
    return out


def _build(raw: list[list[str | None]], row_ys: list[float], rule_y: float | None):
    # 1. which rows are header rows
    n_header = sum(1 for y in row_ys if rule_y is not None and y < rule_y) or 1
    header_rows = raw[:n_header]
    body = [[c or "" for c in r] for r in raw[n_header:]]

    # 2. a None in a header row is the right half of a spanning cell: copy from the left
    fixed_header = []
    for r in header_rows:
        row, last = [], ""
        for c in r:
            if c is None:
                row.append(last)
            else:
                row.append(c)
                last = c
        fixed_header.append(row)

    # 3. merge body rows that are just the wrapped second line of the row above
    merged: list[list[str]] = []
    for r in body:
        if merged and _is_continuation(r, merged[-1]) and "\n" not in "".join(r):
            merged[-1] = [join_wrapped(a, b) for a, b in zip(merged[-1], r, strict=False)]
        else:
            merged.append(r)
    merged = _split_multiline_rows(merged)

    # 4. columns that are empty in every body row are header-splitting artefacts:
    #    fold their header text into the column on their left
    ncols = len(fixed_header[0])
    keep = [j for j in range(ncols) if j == 0 or any(r[j] for r in merged)]
    for j in range(ncols):
        if j in keep:
            continue
        left = max(k for k in keep if k < j)
        for r in fixed_header:
            if r[j] and r[j] != r[left]:
                r[left] = join_wrapped(r[left], r[j])
    header_rows = [[r[j] for j in keep] for r in fixed_header]
    merged = [[r[j] for j in keep] for r in merged]

    # 5. stack the header rows into one header line per column
    header = []
    for j in range(len(keep)):
        text = ""
        for r in header_rows:
            if r[j] and r[j] not in text:
                text = join_wrapped(text, r[j].replace("\n", " "))
        header.append(text)
    return header, merged


def extract_tables(page: pymupdf.Page, page_no: int, text_blocks: list[dict]) -> list[Table]:
    """All tables on one page, each joined to its caption (the block just above it)."""
    tables = []
    for tab in page.find_tables().tables:
        box = pymupdf.Rect(tab.bbox)
        caption_block = _caption_above(box, text_blocks)
        if caption_block is None:
            continue  # not a numbered table (none in this book, but be safe)
        m = TABLE_CAPTION.match(caption_block["text"])
        raw = [[_clean(c) for c in row] for row in tab.extract()]
        row_ys = [(r.bbox[1] + r.bbox[3]) / 2 for r in tab.rows]
        header, rows = _build(raw, row_ys, _header_rule_y(page, box))
        full_box = box | pymupdf.Rect(caption_block["bbox"])
        tables.append(
            Table(
                label=f"Table {m.group(1)}",
                caption=" ".join(m.group(2).split()),
                page=page_no,
                header=header,
                rows=rows,
                bbox=tuple(full_box),
            )
        )
    return tables


def _caption_above(box: pymupdf.Rect, text_blocks: list[dict]) -> dict | None:
    best = None
    for b in text_blocks:
        if not TABLE_CAPTION.match(b["text"]):
            continue
        gap = box.y0 - b["bbox"][3]
        if -2 <= gap <= 30 and (best is None or gap < box.y0 - best["bbox"][3]):
            best = b
    return best
