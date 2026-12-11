"""Image search and image input: the figures as pictures, not only as text.

The book's 18 figures are vector drawings. app/figures.py renders each one to a PNG.
Two things use those pictures:

* Search. jina-clip-v1 has a text encoder and an image encoder trained to put a
  picture and the words that describe it close together in one vector space. The
  PNGs are embedded once (at index time), and each question is embedded with the
  text encoder, so a question is compared with the drawings themselves. This is a
  third ranking next to the text embeddings and BM25 (see app/store.py).
* Answering. When a figure is among the best passages, its PNG is sent to a vision
  LLM together with the text passages (see app/pipeline.py and app/llm.py).

Both run locally / need no extra key for search; jina-clip-v1 (Apache 2.0) is
about 0.9 GB and runs on the CPU through fastembed (ONNX), like the text model.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path

import faiss
import numpy as np

log = logging.getLogger(__name__)

# some hosted vision endpoints refuse large inline images; the book's PNGs are 27-137 KB
MAX_IMAGE_BYTES = 120_000


class ImageEmbedder:
    """A text-image model: embed_images() for the figure PNGs, embed_query() for questions."""

    def __init__(self, model_name: str, cache_dir: Path | None = None):
        from fastembed import TextEmbedding  # heavy import, only when needed

        self.model_name = model_name
        self.cache_dir = str(cache_dir) if cache_dir else None
        self.text_model = TextEmbedding(model_name, cache_dir=self.cache_dir)  # used for every question
        self._image_model = None  # only needed while building the index

    @staticmethod
    def _unit(vectors) -> np.ndarray:
        v = np.array(list(vectors), dtype="float32")
        faiss.normalize_L2(v)  # cosine similarity = inner product of unit vectors
        return v

    def embed_images(self, paths: list[Path]) -> np.ndarray:
        if self._image_model is None:
            from fastembed import ImageEmbedding

            self._image_model = ImageEmbedding(self.model_name, cache_dir=self.cache_dir)
        return self._unit(self._image_model.embed([str(p) for p in paths]))

    def embed_query(self, text: str) -> np.ndarray:
        return self._unit(self.text_model.embed([text]))


def image_bytes(path: Path, max_bytes: int = MAX_IMAGE_BYTES) -> bytes:
    """The PNG to send to a vision LLM, made smaller if it is too large."""
    data = path.read_bytes()
    if len(data) <= max_bytes:
        return data
    from PIL import Image  # installed with fastembed

    img = Image.open(io.BytesIO(data))
    while len(data) > max_bytes and min(img.size) > 200:
        img = img.resize((int(img.width * 0.8), int(img.height * 0.8)), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        data = out.getvalue()
    log.info("shrunk %s to %dx%d (%d KB) for the vision model", path.name, img.width, img.height, len(data) // 1024)
    return data
