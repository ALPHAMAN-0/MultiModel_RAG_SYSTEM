"""Cut the parsed book into chunks for retrieval.

Rules (the reasons are in README.md, "Chunking"):

* A table is one chunk: caption + markdown grid + one line per row.
* A figure is one chunk: caption + vision description + text found inside it.
* Text is packed block by block inside one section, up to MAX_CHARS
  (~1200 characters, about 250 tokens). A block (a paragraph, a definition, a
  worked example, a key idea, or a paragraph with its equation) is never split,
  so a formula or a worked example can never be cut in half.
* Worked examples are always a chunk of their own: they hold the numbers that
  calculation questions need, and a focused chunk is easier to find.
* A new chunk starts at every page break, so each chunk cites exactly one page.
* A chunk is cited by the page number printed in the book (`page_label`), which is not
  the PDF page: the cover, preface and contents come first.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from app.figures import Figure
from app.parser import Block, Document, printed_page_label
from app.tables import Table

MAX_CHARS = 1200
STANDALONE = {"worked_example"}


@dataclass
class Chunk:
    id: str
    text: str  # what is embedded and shown to the LLM
    section: str  # "3.5 Regularisation"
    page: int  # PDF page, 1-48
    type: str  # text | table | figure | formula
    label: str = ""  # "Table 3.5.1", "Figure 7.1.1", "Equation 4.1.1" or ""
    chapter: str = ""
    extra: dict = field(default_factory=dict)  # table markdown, figure image name, ...
    page_label: str = ""  # the page number printed in the book: "14" (PDF page 18), "ii"

    @property
    def printed_page(self) -> int | str:
        """The page an answer cites: the printed number (an int), or the roman
        numeral of a front-matter page ("ii"). The PDF page if no label is known."""
        label = self.page_label or str(self.page)
        return int(label) if label.isdigit() else label

    def to_dict(self) -> dict:
        return asdict(self)


def _header(chapter: str, section: str, page_label: str) -> str:
    """Where the chunk comes from. Embedded with the text, so a chunk about
    'penalty on weights' still matches a question that only says 'regularisation'."""
    parts = [p for p in (chapter, section) if p] + [f"page {page_label}"]
    return "[" + " | ".join(parts) + "]"


def table_chunk(t: Table, chapter: str, page_label: str = "") -> Chunk:
    page_label = page_label or str(t.page)
    text = (
        f"{_header(chapter, t.section, page_label)}\n"
        f"{t.label}. {t.caption}\n\n{t.to_markdown()}\n\nRow by row:\n{t.to_row_sentences()}"
    )
    return Chunk(
        id="",
        text=text,
        section=t.section,
        page=t.page,
        type="table",
        label=t.label,
        chapter=chapter,
        extra={"caption": t.caption, "markdown": t.to_markdown()},
        page_label=page_label,
    )


def figure_chunk(f: Figure, chapter: str, page_label: str = "") -> Chunk:
    page_label = page_label or str(f.page)
    parts = [f"{_header(chapter, f.section, page_label)}", f"{f.label}. {f.caption}"]
    if f.description:
        parts.append(f"Figure description: {f.description}")
    if f.inner_text:
        parts.append(f"Text printed inside the figure: {f.inner_text}")
    return Chunk(
        id="",
        text="\n".join(parts),
        section=f.section,
        page=f.page,
        type="figure",
        label=f.label,
        chapter=chapter,
        extra={"caption": f.caption, "image": f"{f.slug}.png"},
        page_label=page_label,
    )


def _text_chunk(blocks: list[Block], page_label: str = "") -> Chunk:
    first = blocks[0]
    page_label = page_label or str(first.page)
    equations = [e for b in blocks for e in b.equations]
    body = "\n\n".join(b.text for b in blocks)
    return Chunk(
        id="",
        text=f"{_header(first.chapter, first.section, page_label)}\n{body}",
        section=first.section,
        page=first.page,
        type="formula" if equations else "text",
        label=equations[0] if equations else "",
        chapter=first.chapter,
        extra={"kinds": sorted({b.kind for b in blocks}), "equations": equations},
        page_label=page_label,
    )


def chunk_document(doc: Document) -> list[Chunk]:
    chunks: list[Chunk] = []
    group: list[Block] = []

    def printed(pdf_page: int) -> str:
        return printed_page_label(doc.page_labels, pdf_page)

    def flush():
        if group:
            chunks.append(_text_chunk(group, printed(group[0].page)))
            group.clear()

    for b in doc.blocks:
        if b.table:
            flush()
            chunks.append(table_chunk(b.table, b.chapter, printed(b.table.page)))
            continue
        if b.figure:
            flush()
            chunks.append(figure_chunk(b.figure, b.chapter, printed(b.figure.page)))
            continue
        if b.kind in STANDALONE:
            flush()
            group.append(b)
            flush()
            continue
        if group:
            size = sum(len(x.text) for x in group) + len(b.text)
            if b.section != group[0].section or b.page != group[-1].page or size > MAX_CHARS:
                flush()
        group.append(b)
    flush()

    for i, c in enumerate(chunks):
        c.id = f"c{i:03d}"
    return chunks
