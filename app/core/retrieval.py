"""Retrieval: find the knowledge-base chunks most relevant to a question."""

from app.core.interfaces import Embedder, VectorStore
from app.core.models import Lang, SearchResult


class Retriever:
    def __init__(self, embedder: Embedder, store: VectorStore, top_k: int = 4) -> None:
        self.embedder = embedder
        self.store = store
        self.top_k = top_k

    def retrieve(self, question: str, lang: Lang | None = None) -> list[SearchResult]:
        """Return the top-k chunks, best first.

        The model is multilingual, so an Italian question also matches English chunks;
        `lang` only picks which copy of the knowledge base is searched (and shown as sources).
        """
        query_vector = self.embedder.embed([question])[0]
        return self.store.search(query_vector, top_k=self.top_k, lang=lang)
