"""A tiny in-memory vector store on numpy, saved to disk as .npy + .json.

Fine for a knowledge base of a few hundred chunks. Hidden behind the
`VectorStore` port, so it can be replaced by Chroma or pgvector later.
"""

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from app.core.embeddings import normalize
from app.core.models import Chunk, Lang, SearchResult

VECTORS_FILE = "vectors.npy"
CHUNKS_FILE = "chunks.json"


class NumpyVectorStore:
    def __init__(self, embedding_model: str = "") -> None:
        self.embedding_model = embedding_model  # saved with the index to detect mismatches
        self._chunks: list[Chunk] = []
        self._vectors: np.ndarray | None = None

    def __len__(self) -> int:
        return len(self._chunks)

    def add(self, chunks: Sequence[Chunk], vectors: np.ndarray) -> None:
        vectors = np.asarray(vectors, dtype=np.float32)
        if vectors.ndim != 2 or len(vectors) != len(chunks):
            raise ValueError(
                f"Expected {len(chunks)} vectors as a 2-D array, got shape {vectors.shape}"
            )
        if self._vectors is not None and vectors.shape[1] != self._vectors.shape[1]:
            expected = self._vectors.shape[1]
            raise ValueError(f"Vector size {vectors.shape[1]} != store vector size {expected}")
        vectors = normalize(vectors)
        self._vectors = vectors if self._vectors is None else np.vstack([self._vectors, vectors])
        self._chunks.extend(chunks)

    def search(
        self, query_vector: np.ndarray, top_k: int, lang: Lang | None = None
    ) -> list[SearchResult]:
        if self._vectors is None or top_k <= 0:
            return []
        scores = self._vectors @ normalize(np.asarray(query_vector).reshape(-1))
        if lang is not None:
            mask = np.array([c.lang == lang for c in self._chunks])
            scores = np.where(mask, scores, -np.inf)
        best = np.argsort(-scores)[:top_k]
        return [
            SearchResult(chunk=self._chunks[i], score=float(scores[i]))
            for i in best
            if np.isfinite(scores[i])
        ]

    def save(self, index_dir: str | Path) -> None:
        if self._vectors is None:
            raise ValueError("Cannot save an empty vector store")
        index_dir = Path(index_dir)
        index_dir.mkdir(parents=True, exist_ok=True)
        np.save(index_dir / VECTORS_FILE, self._vectors)
        payload = {
            "embedding_model": self.embedding_model,
            "chunks": [c.model_dump() for c in self._chunks],
        }
        (index_dir / CHUNKS_FILE).write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
        )

    @classmethod
    def load(cls, index_dir: str | Path) -> "NumpyVectorStore":
        index_dir = Path(index_dir)
        if not (index_dir / VECTORS_FILE).exists():
            raise FileNotFoundError(
                f"No index in {index_dir}. Build it first: python -m app.core.ingest"
            )
        payload = json.loads((index_dir / CHUNKS_FILE).read_text(encoding="utf-8"))
        store = cls(embedding_model=payload.get("embedding_model", ""))
        store.add(
            [Chunk.model_validate(c) for c in payload["chunks"]],
            np.load(index_dir / VECTORS_FILE),
        )
        return store
