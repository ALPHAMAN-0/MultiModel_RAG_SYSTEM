"""Embeddings, the FAISS index and hybrid search.

* Dense search: BAAI/bge-small-en-v1.5 (384-d, runs locally through fastembed/ONNX,
  no API key, no PyTorch) in a FAISS IndexFlatIP. With ~160 chunks an exact
  (flat) index is instant; approximate indexes only pay off at ~100k+ vectors.
* Keyword search: BM25 over the same chunks. It catches exact terms the embedding
  can blur, such as "lasso", "k-NN" or "Table 3.5.1".
* The two rankings are merged with reciprocal rank fusion (RRF), which needs no
  score calibration between the two very different score scales.
* Image search (optional, app/images.py): the figure PNGs are embedded with
  jina-clip-v1, and the question is compared with the pictures themselves. The few
  best figures form a third ranking, merged with a lower weight, because a picture
  match is a weaker signal than a text match (see TEST_REPORT.md).
* If the question names a table, figure or equation ("Figure 7.1.1"), that chunk
  is put first: the user told us exactly where to look.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np
from rank_bm25 import BM25Okapi

from app.chunker import Chunk
from app.images import ImageEmbedder

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RRF_K = 60
IMAGE_WEIGHT = 0.2  # an image match counts a fifth of a text match in the fusion (tuned, TEST_REPORT.md)
IMAGE_POOL = 3  # only the best few pictures take part
# Raised when what an index stores changes, so an index saved by an older version is rebuilt
# rather than loaded (loading it could fail, or silently use the old chunks).
# 2: chunks had a `page_label` (printed page numbers; reverted, the task wants PDF pages).
# 3: the contents pages are no longer indexed.
INDEX_FORMAT = 3
LABEL_REF = re.compile(r"\b(table|figure|fig\.?|equation|eq\.?)\s*([0-9a]+\.\d+\.\d+)", re.I)
_STOP = set(
    "a an the of to in on for and or is are was were be by with as at from that this it its "
    "what which who how why when does do did can could would should about into than then "
    "there their them they you your i me my we our".split()
)


def named_labels(text: str) -> list[str]:
    """The tables, figures and equations a text names, as by_label keys: ["figure 7.1.1", ...]."""
    keys: list[str] = []
    for kind, number in LABEL_REF.findall(text):
        word = {"fig": "figure", "eq": "equation"}.get(kind.lower().rstrip("."), kind.lower())
        key = f"{word} {number.lower()}"
        if key not in keys:
            keys.append(key)
    return keys


def unknown_labels(text: str, known: set[str]) -> list[str]:
    """Labels the text names that are not in the book, written as the book would: ["Table 9.9.9"]."""
    out = []
    for key in named_labels(text):
        if key not in known:
            word, number = key.split(" ", 1)
            out.append(f"{word.capitalize()} {number.upper()}")
    return out


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*", text.lower())
    return [t for t in tokens if t not in _STOP]


class Embedder:
    def __init__(self, model_name: str, cache_dir: Path | None = None):
        from fastembed import TextEmbedding  # heavy import, only when needed

        self.model_name = model_name
        self.model = TextEmbedding(model_name, cache_dir=str(cache_dir) if cache_dir else None)

    def _embed(self, texts: list[str]) -> np.ndarray:
        vecs = np.array(list(self.model.embed(texts)), dtype="float32")
        faiss.normalize_L2(vecs)  # cosine similarity = inner product of unit vectors
        return vecs

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts)

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([BGE_QUERY_PREFIX + text])


@dataclass
class Hit:
    chunk: Chunk
    score: float  # fused (RRF) score, used for ranking
    similarity: float  # cosine similarity to the question, used by the "I don't know" gate
    bm25: float
    forced: bool = False  # named explicitly in the question
    image_similarity: float | None = None  # question vs. the figure's picture (figures only)


class VectorStore:
    def __init__(
        self,
        chunks: list[Chunk],
        vectors: np.ndarray,
        embedder: Embedder,
        meta: dict | None = None,
        image_embedder: ImageEmbedder | None = None,
        image_vectors: np.ndarray | None = None,
    ):
        self.chunks = chunks
        self.embedder = embedder
        self.meta = meta or {}
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)
        self.bm25 = BM25Okapi([tokenize(c.text) for c in chunks])
        self.by_label = {c.label.lower(): i for i, c in enumerate(chunks) if c.label}
        # every label the book has: its own chunk, or named in a chunk's text
        self.known_labels = set(self.by_label) | {key for c in chunks for key in named_labels(c.text)}

        # image search: one vector per figure picture, row j belongs to chunk image_rows[j]
        self.image_embedder: ImageEmbedder | None = None
        self.image_weight, self.image_pool = IMAGE_WEIGHT, IMAGE_POOL
        if image_embedder is not None and image_vectors is not None and len(image_vectors):
            position = {c.id: i for i, c in enumerate(chunks)}
            self.image_rows = [position[cid] for cid in self.meta["image_chunks"]]
            self.image_index = faiss.IndexFlatIP(image_vectors.shape[1])
            self.image_index.add(image_vectors)
            self.image_embedder = image_embedder

    # ------------------------------------------------------------------ build / io

    @classmethod
    def build(
        cls,
        chunks: list[Chunk],
        embedder: Embedder,
        pdf_path: Path | None = None,
        image_embedder: ImageEmbedder | None = None,
        figures_dir: Path | None = None,
    ) -> VectorStore:
        vectors = embedder.embed_documents([c.text for c in chunks])
        meta = {
            "format": INDEX_FORMAT,
            "embed_model": embedder.model_name,
            "dim": int(vectors.shape[1]),
            "chunks": len(chunks),
            "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "pdf_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest() if pdf_path else "",
        }
        image_vectors = None
        if image_embedder is not None and figures_dir is not None:
            figures = [
                c for c in chunks if c.type == "figure" and (figures_dir / c.extra.get("image", "-")).is_file()
            ]
            if figures:
                image_vectors = image_embedder.embed_images([figures_dir / c.extra["image"] for c in figures])
            meta.update(image_model=image_embedder.model_name, image_chunks=[c.id for c in figures])
        return cls(chunks, vectors, embedder, meta, image_embedder, image_vectors)

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(directory / "faiss.index"))
        (directory / "chunks.json").write_text(
            json.dumps([c.to_dict() for c in self.chunks], indent=1, ensure_ascii=False), encoding="utf-8"
        )
        (directory / "meta.json").write_text(json.dumps(self.meta, indent=2), encoding="utf-8")
        if self.image_embedder is not None:
            faiss.write_index(self.image_index, str(directory / "image.index"))

    @classmethod
    def load(cls, directory: Path, embedder: Embedder, image_embedder: ImageEmbedder | None = None) -> VectorStore:
        index = faiss.read_index(str(directory / "faiss.index"))
        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        if meta.get("format", 1) != INDEX_FORMAT:
            raise ValueError(
                f"index has format {meta.get('format', 1)}, this version needs {INDEX_FORMAT}: rebuild it"
            )
        chunks = [Chunk(**c) for c in json.loads((directory / "chunks.json").read_text(encoding="utf-8"))]
        if meta.get("embed_model") != embedder.model_name:
            raise ValueError(
                f"index was built with {meta.get('embed_model')}, not {embedder.model_name}: rebuild it"
            )
        vectors = index.reconstruct_n(0, index.ntotal)
        image_vectors = None
        if image_embedder is not None:
            if meta.get("image_model") != image_embedder.model_name:
                raise ValueError(
                    f"index has no image search with {image_embedder.model_name} "
                    f"(it has {meta.get('image_model') or 'none'}): rebuild it"
                )
            if meta.get("image_chunks"):
                image_index = faiss.read_index(str(directory / "image.index"))
                image_vectors = image_index.reconstruct_n(0, image_index.ntotal)
        return cls(chunks, vectors, embedder, meta, image_embedder, image_vectors)

    # ------------------------------------------------------------------ search

    def search(self, query: str, k: int = 6, pool: int = 30) -> list[Hit]:
        qvec = self.embedder.embed_query(query)
        sims, ids = self.index.search(qvec, min(pool, len(self.chunks)))
        dense_rank = [int(i) for i in ids[0] if i >= 0]
        similarity = {int(i): float(s) for i, s in zip(ids[0], sims[0], strict=True) if i >= 0}

        bm25_scores = self.bm25.get_scores(tokenize(query))
        bm25_rank = [int(i) for i in np.argsort(-bm25_scores)[:pool] if bm25_scores[i] > 0]

        image_rank: list[int] = []
        image_similarity: dict[int, float] = {}
        if self.image_embedder is not None:
            isims, iids = self.image_index.search(self.image_embedder.embed_query(query), self.image_index.ntotal)
            for j, s in zip(iids[0], isims[0], strict=True):
                if j >= 0:
                    image_similarity[self.image_rows[j]] = float(s)
            image_rank = [self.image_rows[j] for j in iids[0][: self.image_pool] if j >= 0]

        fused: dict[int, float] = {}
        for weight, ranking in ((1.0, dense_rank), (1.0, bm25_rank), (self.image_weight, image_rank)):
            for rank, i in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + weight / (RRF_K + rank + 1)

        forced = []
        for key in named_labels(query):
            i = self.by_label.get(key)
            if i is not None and i not in forced:
                forced.append(i)

        order = forced + [i for i in sorted(fused, key=lambda i: -fused[i]) if i not in forced]
        hits = []
        for i in order[:k]:
            sim = similarity.get(i)
            if sim is None:  # not in the dense pool: compute it directly
                sim = float(self.index.reconstruct(i) @ qvec[0])
            hits.append(
                Hit(
                    self.chunks[i],
                    fused.get(i, 0.0),
                    sim,
                    float(bm25_scores[i]),
                    i in forced,
                    image_similarity.get(i),
                )
            )
        return hits

    def labels_not_in_book(self, text: str) -> list[str]:
        """The tables, figures and equations the text names that the book does not have."""
        return unknown_labels(text, self.known_labels)
