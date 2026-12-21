"""Fast tests with hand-made vectors (no embedding model needed)."""

import numpy as np
import pytest

from app.core.ingest import build_index
from app.core.models import Chunk
from app.core.retrieval import Retriever
from app.core.vector_store import NumpyVectorStore


def make_chunk(i: int, lang: str = "en") -> Chunk:
    return Chunk(
        id=f"{lang}/f.md#{i}",
        lang=lang,
        doc_title="Doc",
        title=f"T{i}",
        text=f"text {i}",
        source_file=f"{lang}/f.md",
    )


@pytest.fixture
def store():
    s = NumpyVectorStore(embedding_model="test-model")
    s.add(
        [make_chunk(0), make_chunk(1), make_chunk(2, "it")],
        np.array([[1, 0, 0], [0, 1, 0], [0.9, 0.1, 0]], dtype=np.float32),
    )
    return s


def test_search_returns_best_first(store):
    results = store.search(np.array([1, 0, 0]), top_k=3)
    assert [r.chunk.id for r in results] == ["en/f.md#0", "it/f.md#2", "en/f.md#1"]
    assert results[0].score == pytest.approx(1.0)
    assert results[0].score >= results[1].score >= results[2].score


def test_vectors_are_normalized_so_scores_are_cosine(store):
    results = store.search(np.array([10, 0, 0]), top_k=1)  # length does not matter
    assert results[0].score == pytest.approx(1.0)


def test_top_k_limits_results(store):
    assert len(store.search(np.array([1, 0, 0]), top_k=1)) == 1
    assert len(store.search(np.array([1, 0, 0]), top_k=10)) == 3


def test_lang_filter(store):
    results = store.search(np.array([1, 0, 0]), top_k=3, lang="it")
    assert [r.chunk.id for r in results] == ["it/f.md#2"]


def test_empty_store_returns_nothing():
    assert NumpyVectorStore().search(np.array([1.0, 0.0]), top_k=3) == []


def test_wrong_number_of_vectors_is_rejected():
    with pytest.raises(ValueError):
        NumpyVectorStore().add([make_chunk(0)], np.zeros((2, 3)))


def test_different_vector_size_is_rejected(store):
    with pytest.raises(ValueError):
        store.add([make_chunk(9)], np.zeros((1, 5)))


def test_save_and_load_roundtrip(store, tmp_path):
    store.save(tmp_path)
    loaded = NumpyVectorStore.load(tmp_path)
    assert len(loaded) == 3
    assert loaded.embedding_model == "test-model"
    query = np.array([0, 1, 0])
    assert [r.chunk for r in loaded.search(query, 3)] == [r.chunk for r in store.search(query, 3)]


def test_load_missing_index_explains_what_to_do(tmp_path):
    with pytest.raises(FileNotFoundError, match="app.core.ingest"):
        NumpyVectorStore.load(tmp_path / "nope")


class KeywordEmbedder:
    """Fake embedder: one dimension per keyword. Good enough to test the pipeline."""

    KEYWORDS = ("breakfast", "dog", "parking")

    def embed(self, texts):
        return np.array(
            [[float(k in t.lower()) for k in self.KEYWORDS] + [0.01] for t in texts],
            dtype=np.float32,
        )


def test_build_index_and_retrieve_with_fake_embedder(tmp_path):
    (tmp_path / "en").mkdir()
    (tmp_path / "it").mkdir()
    (tmp_path / "en" / "food.md").write_text("# Food\n\n## Breakfast\n\nBreakfast at 8.\n")
    (tmp_path / "en" / "pets.md").write_text("# Pets\n\n## Dogs\n\nYour dog is welcome.\n")
    embedder = KeywordEmbedder()
    store = build_index(tmp_path, embedder)
    results = Retriever(embedder, store, top_k=1).retrieve("Can I bring my dog?", lang="en")
    assert results[0].chunk.source_file == "en/pets.md"
