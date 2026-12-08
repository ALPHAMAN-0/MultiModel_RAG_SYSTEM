"""Show what the parser extracts, page by page, before anything is embedded.

    python -m scripts.inspect_pages                 # every page
    python -m scripts.inspect_pages --pages 16 33   # some pages
    python -m scripts.inspect_pages --summary       # counts + all table/figure labels
    python -m scripts.inspect_pages --write data/extraction_preview.md
"""

from __future__ import annotations

import argparse
from pathlib import Path

from app.config import settings
from app.parser import Document, parse_pdf


def render(doc: Document, pages: set[int] | None = None) -> str:
    out = []
    current = None
    for b in doc.blocks:
        if pages and b.page not in pages:
            continue
        if b.page != current:
            current = b.page
            out.append(f"\n## PDF page {b.page}\n")
        tag = f"[{b.kind}{' ' + b.label if b.label else ''}] ({b.section})"
        if b.table:
            t = b.table
            out.append(f"{tag}\n**{t.label}. {t.caption}**\n\n{t.to_markdown()}\n")
        elif b.figure:
            f = b.figure
            out.append(
                f"{tag}\n**{f.label}. {f.caption}**\n"
                f"- bbox: {[round(v) for v in f.bbox]}\n- text inside: {f.inner_text or '(none)'}\n"
            )
        else:
            eq = f" equations={b.equations}" if b.equations else ""
            out.append(f"{tag}{eq}\n{b.text}\n")
    return "\n".join(out)


def summary(doc: Document) -> str:
    kinds: dict[str, int] = {}
    for b in doc.blocks:
        kinds[b.kind] = kinds.get(b.kind, 0) + 1
    lines = [f"pages: {doc.page_count}", f"blocks by kind: {kinds}"]
    lines.append(f"tables ({len(doc.tables)}):")
    lines += [f"  {t.label:<12} p{t.page:<3} {t.section:<45} {t.caption}" for t in doc.tables]
    lines.append(f"figures ({len(doc.figures)}):")
    lines += [f"  {f.label:<13} p{f.page:<3} {f.section:<45} {f.caption[:60]}" for f in doc.figures]
    eqs = [(b.page, b.section, e) for b in doc.blocks for e in b.equations]
    lines.append(f"equations ({len(eqs)}):")
    lines += [f"  {e:<15} p{p:<3} {s}" for p, s, e in eqs]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=Path, default=settings.pdf_path)
    ap.add_argument("--pages", type=int, nargs="*")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--write", type=Path, help="write the full preview as markdown")
    args = ap.parse_args()

    doc = parse_pdf(args.pdf)
    if args.summary:
        print(summary(doc))
        return
    text = render(doc, set(args.pages) if args.pages else None)
    if args.write:
        args.write.write_text(f"# Extraction preview\n\n```\n{summary(doc)}\n```\n{text}", encoding="utf-8")
        print(f"wrote {args.write}")
    else:
        print(text)


if __name__ == "__main__":
    main()
