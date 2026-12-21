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


def test_real_app_startup_builds_index_and_answers(tmp_path):
    """Start the real FastAPI app: the index is built at startup if it is missing."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    settings = Settings(_env_file=None, index_dir=str(tmp_path / "index"))
    with TestClient(create_app(settings=settings)) as client:
        health = client.get("/health").json()
        reply = client.post("/api/chat", json={"message": "What time is check-out?"}).json()
    assert health["llm_provider"] == "mock"
    assert health["index_chunks"] > 100
    assert (tmp_path / "index" / "vectors.npy").exists()
    assert "10:30" in reply["answer"]
