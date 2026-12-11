"""PDF -> blocks -> chunks -> embeddings -> FAISS index on disk."""

from __future__ import annotations

import logging
from pathlib import Path

from app.chunker import Chunk, chunk_document
from app.config import Settings
from app.figures import load_descriptions, render_figure
from app.images import ImageEmbedder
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


def make_image_embedder(settings: Settings) -> ImageEmbedder | None:
    """None when image search is switched off (IMAGE_EMBED_MODEL=none)."""
    return ImageEmbedder(settings.image_embed_model, settings.embed_cache) if settings.image_embed_model else None


def _configure(store: VectorStore, settings: Settings) -> VectorStore:
    store.image_weight, store.image_pool = settings.image_weight, settings.image_pool
    return store


def build_index(
    settings: Settings, embedder: Embedder | None = None, image_embedder: ImageEmbedder | None = None
) -> VectorStore:
    embedder = embedder or Embedder(settings.embed_model, settings.embed_cache)
    if image_embedder is None:
        image_embedder = make_image_embedder(settings)
    chunks = build_chunks(settings)
    store = VectorStore.build(chunks, embedder, settings.pdf_path, image_embedder, settings.figures_dir)
    store.save(settings.index_dir)
    images = len(store.meta.get("image_chunks", []))
    log.info("index built: %d chunks, %d figure images -> %s", len(chunks), images, settings.index_dir)
    return _configure(store, settings)


def index_exists(index_dir: Path) -> bool:
    return all((index_dir / f).exists() for f in ("faiss.index", "chunks.json", "meta.json"))


def load_or_build(settings: Settings) -> VectorStore:
    embedder = Embedder(settings.embed_model, settings.embed_cache)
    image_embedder = make_image_embedder(settings)
    if index_exists(settings.index_dir):
        try:
            return _configure(VectorStore.load(settings.index_dir, embedder, image_embedder), settings)
        except (ValueError, RuntimeError) as exc:  # other models, or the image index is missing
            log.warning("%s", exc)
    return build_index(settings, embedder, image_embedder)
