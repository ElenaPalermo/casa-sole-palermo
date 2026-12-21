"""The whole core on the real knowledge base: real embeddings + Mock LLM."""

from pathlib import Path

import pytest

from app.config import Settings
from app.core.assistant import Assistant
from app.core.embeddings import FastEmbedEmbedder
from app.core.ingest import build_index
from app.core.llm import MockLLMProvider
from app.core.models import AssistantRequest
from app.core.retrieval import Retriever

pytestmark = pytest.mark.model

KB_DIR = Path(__file__).resolve().parent.parent / "knowledge_base"


@pytest.fixture(scope="module")
def assistant():
    settings = Settings(_env_file=None)
    embedder = FastEmbedEmbedder()
    retriever = Retriever(embedder, build_index(KB_DIR, embedder), top_k=settings.retrieval_top_k)
    return Assistant(retriever, MockLLMProvider(), settings.similarity_threshold)


def ask(assistant, text, lang):
    return assistant.answer_question(AssistantRequest(text=text, lang=lang))


def test_breakfast_question_is_answered_with_the_time(assistant):
    reply = ask(assistant, "What time is breakfast?", "en")
    assert reply.needs_human_handoff is False
    assert "8:00 to 10:30" in reply.answer
    assert reply.sources[0].title.startswith("Breakfast")


def test_italian_question(assistant):
    reply = ask(assistant, "Posso portare il cane?", "it")
    assert reply.needs_human_handoff is False
    assert "10 kg" in reply.answer
    assert reply.sources[0].title == "Regole della casa — Animali domestici"


def test_off_topic_question_is_handed_off(assistant):
    reply = ask(assistant, "Tell me a joke", "en")
    assert reply.needs_human_handoff is True
    assert reply.sources == []
