"""Check that simple fakes satisfy the ports (this is how the core will be tested)."""

from collections.abc import Sequence

import numpy as np

from app.core.interfaces import NO_ANSWER_MARKER, Embedder, LLMProvider, VectorStore
from app.core.models import Chunk, Lang, SearchResult


class FakeEmbedder:
    def embed(self, texts: Sequence[str]) -> np.ndarray:
        return np.ones((len(texts), 3), dtype=np.float32)


class FakeVectorStore:
    def __init__(self) -> None:
        self._chunks: list[Chunk] = []

    def add(self, chunks: Sequence[Chunk], vectors: np.ndarray) -> None:
        self._chunks.extend(chunks)

    def search(
        self, query_vector: np.ndarray, top_k: int, lang: Lang | None = None
    ) -> list[SearchResult]:
        return [SearchResult(chunk=c, score=1.0) for c in self._chunks[:top_k]]

    def __len__(self) -> int:
        return len(self._chunks)


class FakeLLM:
    name = "fake"

    def generate(self, question: str, context: Sequence[Chunk], lang: Lang, history=()) -> str:
        return context[0].text if context else NO_ANSWER_MARKER


def test_fakes_satisfy_protocols():
    assert isinstance(FakeEmbedder(), Embedder)
    assert isinstance(FakeVectorStore(), VectorStore)
    assert isinstance(FakeLLM(), LLMProvider)


def test_object_without_methods_is_not_a_provider():
    assert not isinstance(object(), LLMProvider)
    assert not isinstance(object(), VectorStore)


def test_fake_llm_returns_marker_without_context():
    assert FakeLLM().generate("Do you host weddings?", [], "en") == NO_ANSWER_MARKER
