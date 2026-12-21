import pytest
from pydantic import ValidationError

from app.core.models import (
    MAX_QUESTION_LENGTH,
    AssistantReply,
    AssistantRequest,
    Chunk,
    SearchResult,
    Source,
)


class TestAssistantRequest:
    def test_valid_request(self):
        req = AssistantRequest(text="What time is breakfast?", lang="en", session_id="abc")
        assert req.text == "What time is breakfast?"
        assert req.lang == "en"
        assert req.session_id == "abc"

    def test_defaults(self):
        req = AssistantRequest(text="Ciao")
        assert req.lang == "en"
        assert req.session_id is None

    def test_strips_whitespace(self):
        assert AssistantRequest(text="  Wi-Fi?  \n").text == "Wi-Fi?"

    @pytest.mark.parametrize("text", ["", "   ", "\n\t"])
    def test_empty_text_is_rejected(self, text):
        with pytest.raises(ValidationError):
            AssistantRequest(text=text)

    def test_too_long_text_is_rejected(self):
        with pytest.raises(ValidationError):
            AssistantRequest(text="a" * (MAX_QUESTION_LENGTH + 1))

    @pytest.mark.parametrize("lang", ["ru", "fr", "EN", ""])
    def test_unsupported_lang_is_rejected(self, lang):
        with pytest.raises(ValidationError):
            AssistantRequest(text="Hello", lang=lang)

    def test_is_immutable(self):
        req = AssistantRequest(text="Hello")
        with pytest.raises(ValidationError):
            req.text = "changed"


class TestAssistantReply:
    def test_defaults(self):
        reply = AssistantReply(answer="Breakfast is from 8:00 to 10:30.")
        assert reply.sources == []
        assert reply.needs_human_handoff is False

    def test_json_shape(self):
        reply = AssistantReply(
            answer="I'll pass your question to the host.",
            sources=[Source(title="Breakfast", snippet="Served from 8:00")],
            needs_human_handoff=True,
        )
        assert reply.model_dump() == {
            "answer": "I'll pass your question to the host.",
            "sources": [{"title": "Breakfast", "snippet": "Served from 8:00"}],
            "needs_human_handoff": True,
        }

    def test_default_sources_are_not_shared(self):
        a, b = AssistantReply(answer="a"), AssistantReply(answer="b")
        a.sources.append(Source(title="t", snippet="s"))
        assert b.sources == []


def test_search_result_holds_chunk_and_score():
    chunk = Chunk(
        id="en/breakfast.md#1",
        lang="en",
        doc_title="Breakfast",
        title="Breakfast time and place",
        text="Breakfast is served from 8:00 to 10:30.",
        source_file="en/breakfast.md",
    )
    result = SearchResult(chunk=chunk, score=0.82)
    assert result.chunk.lang == "en"
    assert result.score == pytest.approx(0.82)
    assert chunk.embedding_text() == (
        "Breakfast — Breakfast time and place: Breakfast is served from 8:00 to 10:30."
    )
