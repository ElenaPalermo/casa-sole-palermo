"""Composition root: read the settings and assemble the core.

This is the only place that knows which concrete implementations are used
(Claude or Mock, numpy store, fastembed, Telegram notifications). Adapters call `build_assistant()`.
"""

import logging
from pathlib import Path

from app.adapters.telegram.client import TelegramClient
from app.adapters.telegram.notifier import TelegramHandoffNotifier
from app.config import Settings
from app.core.assistant import Assistant
from app.core.embeddings import FastEmbedEmbedder
from app.core.ingest import build_index
from app.core.interfaces import Embedder, HandoffNotifier, LLMProvider
from app.core.llm import DailyBudgetLLMProvider, FallbackLLMProvider, MockLLMProvider
from app.core.memory import InMemoryConversationStore
from app.core.retrieval import Retriever
from app.core.vector_store import NumpyVectorStore

logger = logging.getLogger(__name__)


def build_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "anthropic":
        if settings.anthropic_api_key is None:
            logger.warning("LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is empty: using Mock")
            return MockLLMProvider()
        from app.core.llm.claude import ClaudeProvider

        claude = ClaudeProvider(
            api_key=settings.anthropic_api_key.get_secret_value(),
            model=settings.anthropic_model,
            max_tokens=settings.llm_max_tokens,
            timeout_seconds=settings.llm_timeout_seconds,
        )
        # Budget protection: N paid calls per day, then (and on any API error) the free Mock.
        budgeted = DailyBudgetLLMProvider(claude, daily_limit=settings.llm_daily_limit)
        return FallbackLLMProvider(primary=budgeted, fallback=MockLLMProvider())
    return MockLLMProvider()


def build_notifier(settings: Settings) -> HandoffNotifier | None:
    """Handoff notifications go to the hosts' Telegram chat, if one is configured."""
    if settings.telegram_hosts_chat_id is None:
        return None
    return TelegramHandoffNotifier(TelegramClient(settings), settings.telegram_hosts_chat_id)


def load_or_build_store(settings: Settings, embedder: Embedder) -> NumpyVectorStore:
    """Load the saved index; build it if it is missing or made with another model."""
    index_dir = Path(settings.index_dir)
    try:
        store = NumpyVectorStore.load(index_dir)
        if store.embedding_model == settings.embedding_model:
            return store
        logger.warning("Index was built with %r: rebuilding", store.embedding_model)
    except FileNotFoundError:
        logger.warning("No index in %s: building it now", index_dir)
    store = build_index(
        settings.knowledge_base_dir, embedder, embedding_model=settings.embedding_model
    )
    store.save(index_dir)
    return store


def build_assistant(settings: Settings) -> Assistant:
    embedder = FastEmbedEmbedder(settings.embedding_model)
    store = load_or_build_store(settings, embedder)
    llm = build_llm(settings)
    logger.info("Assistant ready: %d chunks, LLM provider %r", len(store), llm.name)
    return Assistant(
        retriever=Retriever(embedder, store, top_k=settings.retrieval_top_k),
        llm=llm,
        similarity_threshold=settings.similarity_threshold,
        memory=InMemoryConversationStore(),
        notifier=build_notifier(settings),
    )
