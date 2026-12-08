"""Embeddings, the FAISS index and hybrid search.

* Dense search: BAAI/bge-small-en-v1.5 (384-d, runs locally through fastembed/ONNX,
  no API key, no PyTorch) in a FAISS IndexFlatIP. With ~160 chunks an exact
  (flat) index is instant; approximate indexes only pay off at ~100k+ vectors.
* Keyword search: BM25 over the same chunks. It catches exact terms the embedding
  can blur, such as "lasso", "k-NN" or "Table 3.5.1".
* The two rankings are merged with reciprocal rank fusion (RRF), which needs no
  score calibration between the two very different score scales.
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

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RRF_K = 60
LABEL_REF = re.compile(r"\b(table|figure|fig\.?|equation|eq\.?)\s*([0-9a]+\.\d+\.\d+)", re.I)
_STOP = set(
    "a an the of to in on for and or is are was were be by with as at from that this it its "
    "what which who how why when does do did can could would should about into than then "
    "there their them they you your i me my we our".split()
)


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


class VectorStore:
    def __init__(self, chunks: list[Chunk], vectors: np.ndarray, embedder: Embedder, meta: dict | None = None):
        self.chunks = chunks
        self.embedder = embedder
        self.meta = meta or {}
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)
        self.bm25 = BM25Okapi([tokenize(c.text) for c in chunks])
        self.by_label = {c.label.lower(): i for i, c in enumerate(chunks) if c.label}

    # ------------------------------------------------------------------ build / io

    @classmethod
    def build(cls, chunks: list[Chunk], embedder: Embedder, pdf_path: Path | None = None) -> VectorStore:
        vectors = embedder.embed_documents([c.text for c in chunks])
        meta = {
            "embed_model": embedder.model_name,
            "dim": int(vectors.shape[1]),
            "chunks": len(chunks),
            "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "pdf_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest() if pdf_path else "",
        }
        return cls(chunks, vectors, embedder, meta)

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(directory / "faiss.index"))
        (directory / "chunks.json").write_text(
            json.dumps([c.to_dict() for c in self.chunks], indent=1, ensure_ascii=False), encoding="utf-8"
        )
        (directory / "meta.json").write_text(json.dumps(self.meta, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path, embedder: Embedder) -> VectorStore:
        index = faiss.read_index(str(directory / "faiss.index"))
        chunks = [Chunk(**c) for c in json.loads((directory / "chunks.json").read_text(encoding="utf-8"))]
        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        if meta.get("embed_model") != embedder.model_name:
            raise ValueError(
                f"index was built with {meta.get('embed_model')}, not {embedder.model_name}: rebuild it"
            )
        vectors = index.reconstruct_n(0, index.ntotal)
        return cls(chunks, vectors, embedder, meta)

    # ------------------------------------------------------------------ search

    def search(self, query: str, k: int = 6, pool: int = 30) -> list[Hit]:
        qvec = self.embedder.embed_query(query)
        sims, ids = self.index.search(qvec, min(pool, len(self.chunks)))
        dense_rank = [int(i) for i in ids[0] if i >= 0]
        similarity = {int(i): float(s) for i, s in zip(ids[0], sims[0], strict=True) if i >= 0}

        bm25_scores = self.bm25.get_scores(tokenize(query))
        bm25_rank = [int(i) for i in np.argsort(-bm25_scores)[:pool] if bm25_scores[i] > 0]

        fused: dict[int, float] = {}
        for ranking in (dense_rank, bm25_rank):
            for rank, i in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + rank + 1)

        forced = []
        for kind, number in LABEL_REF.findall(query):
            word = {"fig": "figure", "eq": "equation"}.get(kind.lower().rstrip("."), kind.lower())
            i = self.by_label.get(f"{word} {number}".lower())
            if i is not None and i not in forced:
                forced.append(i)

        order = forced + [i for i in sorted(fused, key=lambda i: -fused[i]) if i not in forced]
        hits = []
        for i in order[:k]:
            sim = similarity.get(i)
            if sim is None:  # not in the dense pool: compute it directly
                sim = float(self.index.reconstruct(i) @ qvec[0])
            hits.append(Hit(self.chunks[i], fused.get(i, 0.0), sim, float(bm25_scores[i]), i in forced))
        return hits
