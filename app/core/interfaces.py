"""Ports: the replaceable parts the core depends on.

The core only talks to these interfaces, never to concrete libraries. This makes
it easy to swap implementations (numpy -> pgvector, Mock -> Claude) and to test
the core with fakes.
"""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

import numpy as np

from app.core.models import Chunk, Lang, SearchResult

# The LLM must reply with exactly this marker when the context has no answer.
NO_ANSWER_MARKER = "NO_ANSWER"


class LLMError(Exception):
    """An LLM provider could not produce an answer (network, auth, rate limit, ...)."""


@runtime_checkable
class Embedder(Protocol):
    """Turns texts into vectors (embeddings)."""

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        """Return a float32 array of shape (len(texts), dim)."""
        ...


@runtime_checkable
class VectorStore(Protocol):
    """Stores chunk vectors and finds the most similar ones."""

    def add(self, chunks: Sequence[Chunk], vectors: np.ndarray) -> None:
        """Add chunks with their vectors (same order, same length)."""
        ...

    def search(
        self, query_vector: np.ndarray, top_k: int, lang: Lang | None = None
    ) -> list[SearchResult]:
        """Return up to top_k results, best first. Optionally filter by language."""
        ...

    def __len__(self) -> int: ...


@runtime_checkable
class LLMProvider(Protocol):
    """Generates an answer grounded only in the given context chunks."""

    name: str

    def generate(self, question: str, context: Sequence[Chunk], lang: Lang) -> str:
        """Return the answer text, or NO_ANSWER_MARKER if the context has no answer."""
        ...
