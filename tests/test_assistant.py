"""answer_question() logic with a fake retriever and fake LLMs (fast, no model)."""

import pytest

from app.core.assistant import Assistant
from app.core.interfaces import NO_ANSWER_MARKER, LLMError
from app.core.llm import MockLLMProvider
from app.core.models import AssistantRequest, Chunk, SearchResult
from app.core.prompts import HANDOFF_MESSAGES

THRESHOLD = 0.25


def chunk(i, title="Breakfast time and place", lang="en", text=None, section=None):
    return Chunk(
        id=f"{lang}/breakfast.md#{i}",
        lang=lang,
        doc_title="Breakfast",
        title=title,
        text=text or f"piece {i}",
        source_file=f"{lang}/breakfast.md",
        section_text=section or f"whole section of {title}",
    )


class FakeRetriever:
    def __init__(self, results):
        self.results, self.calls = results, []

    def retrieve(self, question, lang=None):
        self.calls.append((question, lang))
        return self.results


class RecordingLLM:
    name = "recording"

    def __init__(self, answer="Breakfast is from 8:00 to 10:30.", error=None):
        self.answer, self.error, self.calls = answer, error, []

    def generate(self, question, context, lang, history=()):
        self.calls.append(
            {"question": question, "context": list(context), "lang": lang, "history": list(history)}
        )
        if self.error:
            raise self.error
        return self.answer


def make(results, llm=None):
    llm = llm or RecordingLLM()
    retriever = FakeRetriever(results)
    return Assistant(retriever, llm, similarity_threshold=THRESHOLD), llm, retriever


def ask(assistant, text="What time is breakfast?", lang="en"):
    return assistant.answer_question(AssistantRequest(text=text, lang=lang))


def test_answer_with_sources():
    assistant, llm, _ = make([SearchResult(chunk=chunk(0), score=0.7)])
    reply = ask(assistant)
    assert reply.answer == "Breakfast is from 8:00 to 10:30."
    assert reply.needs_human_handoff is False
    assert [s.title for s in reply.sources] == ["Breakfast — Breakfast time and place"]
    assert reply.sources[0].snippet == "piece 0"


def test_llm_gets_whole_sections_small_to_big():
    assistant, llm, _ = make([SearchResult(chunk=chunk(1), score=0.7)])
    ask(assistant)
    assert llm.calls[0]["context"][0].text == "whole section of Breakfast time and place"


def test_low_score_hands_off_without_calling_llm():
    assistant, llm, _ = make([SearchResult(chunk=chunk(0), score=0.2)])
    reply = ask(assistant, "Tell me a joke")
    assert reply.needs_human_handoff is True
    assert reply.answer == HANDOFF_MESSAGES["en"]
    assert reply.sources == []
    assert llm.calls == []  # no tokens spent


def test_empty_index_hands_off():
    reply = ask(make([])[0])
    assert reply.needs_human_handoff is True


@pytest.mark.parametrize("answer", [NO_ANSWER_MARKER, f"  {NO_ANSWER_MARKER}\n", "NO_ANSWER."])
def test_llm_no_answer_marker_hands_off(answer):
    assistant, _, _ = make([SearchResult(chunk=chunk(0), score=0.4)], RecordingLLM(answer))
    reply = ask(assistant, "Can we have our wedding here?")
    assert reply.needs_human_handoff is True
    assert reply.sources == []


def test_llm_error_hands_off():
    llm = RecordingLLM(error=LLMError("down"))
    reply = ask(make([SearchResult(chunk=chunk(0), score=0.7)], llm)[0])
    assert reply.needs_human_handoff is True


def test_only_chunks_above_threshold_go_to_llm():
    results = [
        SearchResult(chunk=chunk(0, "Breakfast time and place"), score=0.6),
        SearchResult(chunk=chunk(1, "Gluten-free"), score=0.3),
        SearchResult(chunk=chunk(2, "Vegan"), score=0.1),
    ]
    assistant, llm, _ = make(results)
    ask(assistant)
    assert [c.title for c in llm.calls[0]["context"]] == ["Breakfast time and place", "Gluten-free"]


def test_one_entry_per_section():
    results = [SearchResult(chunk=chunk(i), score=0.7 - i * 0.01) for i in range(3)]
    assistant, llm, _ = make(results)
    reply = ask(assistant)
    assert len(llm.calls[0]["context"]) == 1
    assert len(reply.sources) == 1


def test_weak_sections_are_not_shown_as_sources():
    results = [
        SearchResult(chunk=chunk(0, "Breakfast time and place"), score=0.70),
        SearchResult(chunk=chunk(1, "Vegetarian"), score=0.66),
        SearchResult(chunk=chunk(2, "Gluten-free"), score=0.55),  # 0.15 below the best
    ]
    reply = ask(make(results)[0])
    assert [s.title.split(" — ")[1] for s in reply.sources] == [
        "Breakfast time and place",
        "Vegetarian",
    ]


def test_long_snippet_is_shortened():
    long_chunk = chunk(0, text="word " * 100)
    reply = ask(make([SearchResult(chunk=long_chunk, score=0.7)])[0])
    assert len(reply.sources[0].snippet) <= 181
    assert reply.sources[0].snippet.endswith("…")


def test_reply_language_follows_the_question():
    """Italian question on the English site: answer AND sources in Italian."""
    assistant, _, retriever = make([SearchResult(chunk=chunk(0), score=0.1)])
    reply = ask(assistant, "Organizzate matrimoni?", lang="en")
    assert reply.answer == HANDOFF_MESSAGES["it"]
    assert retriever.calls[0][1] == "it"


def test_unclear_question_language_searches_in_request_lang():
    assistant, _, retriever = make([SearchResult(chunk=chunk(0), score=0.7)])
    ask(assistant, "Wi-Fi?", lang="en")
    assert retriever.calls[0][1] == "en"


def test_unclear_question_language_uses_request_lang():
    assistant, llm, _ = make([SearchResult(chunk=chunk(0, lang="it"), score=0.7)])
    ask(assistant, "Wi-Fi?", lang="it")
    assert llm.calls[0]["lang"] == "it"


def test_works_with_mock_provider():
    c = chunk(0, section="Breakfast is served from 8:00 to 10:30.")
    reply = ask(make([SearchResult(chunk=c, score=0.7)], MockLLMProvider())[0])
    assert "8:00 to 10:30" in reply.answer
    assert reply.needs_human_handoff is False
