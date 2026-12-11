"""Build the search index from the PDF.

    python -m scripts.build_index
    python -m scripts.build_index --query "Which algorithms are slow to scale to big data?"
"""

from __future__ import annotations

import argparse
import logging
import sys

from app.config import settings
from app.indexing import build_index
from app.parser import PDFReadError


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", help="run one search after building, to check retrieval")
    args = ap.parse_args()

    try:
        store = build_index(settings)
    except PDFReadError as exc:
        sys.exit(f"Cannot build the index: {exc}")

    types: dict[str, int] = {}
    for c in store.chunks:
        types[c.type] = types.get(c.type, 0) + 1
    print(f"{len(store.chunks)} chunks {types} -> {settings.index_dir}")
    images = len(store.meta.get("image_chunks", []))
    if images:
        print(f"image search: {images} figure pictures embedded with {store.meta['image_model']}")
    elif settings.image_embed_model:
        print(f"image search: off ({settings.image_embed_model} could not be used, see the warnings above)")
    else:
        print("image search: off (IMAGE_EMBED_MODEL=none)")

    if args.query:
        for h in store.search(args.query, k=settings.top_k):
            c = h.chunk
            picture = f" picture={h.image_similarity:.3f}" if h.image_similarity is not None else ""
            print(f"  {h.score:.4f} sim={h.similarity:.3f} bm25={h.bm25:5.1f} {c.id} p{c.printed_page!s:<3} "
                  f"{c.type:<8} {c.label or c.section}{picture}")


if __name__ == "__main__":
    main()
