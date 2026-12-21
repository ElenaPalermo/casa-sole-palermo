"""Build the search index from the knowledge base.

Usage:
    python -m app.core.ingest                       # defaults / env variables
    python -m app.core.ingest --kb knowledge_base --out data/index
"""

import argparse
import logging
import os
import time
from pathlib import Path

from app.core.chunking import load_knowledge_base
from app.core.embeddings import DEFAULT_EMBEDDING_MODEL, FastEmbedEmbedder
from app.core.interfaces import Embedder
from app.core.vector_store import NumpyVectorStore

logger = logging.getLogger(__name__)


def build_index(
    kb_dir: str | Path, embedder: Embedder, embedding_model: str = ""
) -> NumpyVectorStore:
    """Chunk the knowledge base, embed every chunk and put it into a vector store."""
    chunks = load_knowledge_base(kb_dir)
    vectors = embedder.embed([c.embedding_text() for c in chunks])
    store = NumpyVectorStore(embedding_model=embedding_model)
    store.add(chunks, vectors)
    return store


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build the Casa Sole RAG index.")
    parser.add_argument("--kb", default=os.getenv("KNOWLEDGE_BASE_DIR", "knowledge_base"))
    parser.add_argument("--out", default=os.getenv("INDEX_DIR", "data/index"))
    parser.add_argument("--model", default=os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL))
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # hide model-download noise
    started = time.perf_counter()
    logger.info("Loading embedding model %s (downloaded on first run)...", args.model)
    embedder = FastEmbedEmbedder(args.model)
    store = build_index(args.kb, embedder, embedding_model=args.model)
    store.save(args.out)
    logger.info(
        "Indexed %d chunks from %s into %s in %.1fs",
        len(store),
        args.kb,
        args.out,
        time.perf_counter() - started,
    )


if __name__ == "__main__":
    main()
