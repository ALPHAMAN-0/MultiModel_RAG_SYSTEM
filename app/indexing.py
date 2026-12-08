"""PDF -> blocks -> chunks -> embeddings -> FAISS index on disk."""

from __future__ import annotations

import logging
from pathlib import Path

from app.chunker import Chunk, chunk_document
from app.config import Settings
from app.figures import load_descriptions, render_figure
from app.parser import open_pdf, parse_pdf
from app.store import Embedder, VectorStore

log = logging.getLogger(__name__)


def build_chunks(settings: Settings) -> list[Chunk]:
    doc = parse_pdf(settings.pdf_path)
    descriptions = load_descriptions(settings.figure_descriptions)
    missing = []
    for fig in doc.figures:
        fig.description = descriptions.get(fig.label, {}).get("description", "")
        if not fig.description:
            missing.append(fig.label)
    if missing:
        log.warning("no description for %s: only caption + inner text will be searchable", missing)

    # the web page shows the matching figure next to the answer
    pdf = open_pdf(settings.pdf_path)
    for fig in doc.figures:
        if not (settings.figures_dir / f"{fig.slug}.png").exists():
            render_figure(pdf, fig, settings.figures_dir)
    return chunk_document(doc)


def build_index(settings: Settings, embedder: Embedder | None = None) -> VectorStore:
    embedder = embedder or Embedder(settings.embed_model, settings.embed_cache)
    chunks = build_chunks(settings)
    store = VectorStore.build(chunks, embedder, settings.pdf_path)
    store.save(settings.index_dir)
    log.info("index built: %d chunks -> %s", len(chunks), settings.index_dir)
    return store


def index_exists(index_dir: Path) -> bool:
    return all((index_dir / f).exists() for f in ("faiss.index", "chunks.json", "meta.json"))


def load_or_build(settings: Settings) -> VectorStore:
    embedder = Embedder(settings.embed_model, settings.embed_cache)
    if index_exists(settings.index_dir):
        try:
            return VectorStore.load(settings.index_dir, embedder)
        except ValueError as exc:
            log.warning("%s", exc)
    return build_index(settings, embedder)
