"""Retrieval quality with the REAL embedding model and the REAL knowledge base.

Marked `model`: the first run downloads the model (~220 MB).
Skip with:  pytest -m "not model"
"""

from pathlib import Path

import pytest

from app.config import Settings
from app.core.embeddings import FastEmbedEmbedder
from app.core.ingest import build_index
from app.core.retrieval import Retriever

pytestmark = pytest.mark.model

KB_DIR = Path(__file__).resolve().parent.parent / "knowledge_base"
THRESHOLD = Settings(_env_file=None).similarity_threshold


@pytest.fixture(scope="module")
def retriever():
    embedder = FastEmbedEmbedder()
    return Retriever(embedder, build_index(KB_DIR, embedder), top_k=4)


def top_files(results, n=3):
    return [r.chunk.source_file.split("/")[1].removesuffix(".md") for r in results[:n]]


@pytest.mark.parametrize(
    ("question", "lang", "expected_file"),
    [
        ("What time is breakfast?", "en", "breakfast"),
        ("Do you have gluten-free options?", "en", "breakfast"),
        ("Can I bring my dog?", "en", "house-rules"),
        ("Is smoking allowed?", "en", "house-rules"),
        ("How do I get from the airport?", "en", "getting-here"),
        ("Where can I park my car?", "en", "getting-here"),
        ("I arrive at 11 pm, is that ok?", "en", "checkin-checkout"),
        ("Can I leave my luggage after check-out?", "en", "checkin-checkout"),
        ("What is the cancellation policy?", "en", "payments-policies"),
        ("How much is the tourist tax?", "en", "payments-policies"),
        ("Do you provide beach towels?", "en", "amenities"),
        ("Which room has a private terrace?", "en", "rooms"),
        ("How do I get to Mondello beach?", "en", "nearby-tips"),
        ("A che ora è la colazione?", "it", "breakfast"),
        ("Posso portare il cane?", "it", "house-rules"),
        ("Come arrivo dall'aeroporto?", "it", "getting-here"),
        ("Quanto costa la tassa di soggiorno?", "it", "payments-policies"),
        ("C'è il Wi-Fi?", "it", "amenities"),
        ("Dove si trova il B&B?", "it", "about"),
    ],
)
def test_right_file_is_found(retriever, question, lang, expected_file):
    results = retriever.retrieve(question, lang)
    assert expected_file in top_files(results), f"{question!r} -> {top_files(results)}"
    assert all(r.chunk.lang == lang for r in results)


@pytest.mark.parametrize(
    ("question", "search_lang", "expected_file"),
    [
        ("Posso portare il cane?", "en", "house-rules"),  # Italian question, English index
        ("What time is breakfast?", "it", "breakfast"),  # English question, Italian index
    ],
)
def test_cross_language_search(retriever, question, search_lang, expected_file):
    assert expected_file in top_files(retriever.retrieve(question, search_lang))


@pytest.mark.parametrize(
    "question",
    ["What time is check-out?", "Is there a lift?", "Who owns the B&B?", "Dove si trova il B&B?"],
)
def test_covered_questions_are_above_threshold(retriever, question):
    lang = "it" if "Dove" in question else "en"
    assert retriever.retrieve(question, lang)[0].score >= THRESHOLD


@pytest.mark.parametrize(
    ("question", "lang"),
    [
        ("Tell me a joke", "en"),
        ("Who won the football world cup?", "en"),
        ("asdfgh qwerty", "en"),
        ("Chi ha vinto il campionato?", "it"),
    ],
)
def test_off_topic_questions_are_below_threshold(retriever, question, lang):
    assert retriever.retrieve(question, lang)[0].score < THRESHOLD


@pytest.mark.parametrize(
    ("previous", "follow_up", "lang", "expected_file"),
    [
        ("Can I bring my dog?", "How much does it cost?", "en", "house-rules"),
        ("What time is breakfast?", "Is it included?", "en", "breakfast"),
        ("How do I get from the airport?", "How long does it take?", "en", "getting-here"),
        ("Posso portare il cane?", "Quanto costa?", "it", "house-rules"),
        ("A che ora è la colazione?", "È inclusa nel prezzo?", "it", "breakfast"),
    ],
)
def test_follow_up_questions_find_the_previous_topic(
    retriever, previous, follow_up, lang, expected_file
):
    """Conversation memory: the double search must find the section of the earlier topic."""
    from app.core.assistant import Assistant
    from app.core.memory import InMemoryConversationStore
    from app.core.models import AssistantRequest
    from tests.test_assistant import RecordingLLM

    llm = RecordingLLM()
    assistant = Assistant(
        retriever, llm, similarity_threshold=0.25, memory=InMemoryConversationStore()
    )
    for text in (previous, follow_up):
        assistant.answer_question(AssistantRequest(text=text, lang=lang, session_id="s"))

    context = llm.calls[-1]["context"]
    assert context[0].source_file == f"{lang}/{expected_file}.md"
