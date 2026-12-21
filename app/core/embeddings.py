"""Local multilingual embeddings with fastembed (ONNX runtime, no torch, no paid API)."""

from collections.abc import Sequence

import numpy as np

# Supports ~50 languages incl. English and Italian; 384-dim vectors; reads up to 128 tokens.
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def normalize(vectors: np.ndarray) -> np.ndarray:
    """Scale every row to length 1, so a dot product equals cosine similarity."""
    vectors = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.clip(norms, 1e-12, None)


class FastEmbedEmbedder:
    """`Embedder` port implemented with fastembed. The model is downloaded on first use."""

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL, cache_dir: str | None = None):
        from fastembed import TextEmbedding  # heavy import: only when really needed

        self.model_name = model_name
        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        return normalize(np.stack(list(self._model.embed(list(texts)))))
