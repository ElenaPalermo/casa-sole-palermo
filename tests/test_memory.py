"""Conversation memory: the store itself and how the assistant uses it (fast, no model)."""

from app.core.assistant import Assistant
from app.core.interfaces import NO_ANSWER_MARKER, ConversationStore, HandoffNotifier
from app.core.memory import InMemoryConversationStore
from app.core.models import AssistantRequest, Chunk, SearchResult, Turn
from tests.test_assistant import THRESHOLD, RecordingLLM


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def turn(i):
    return Turn(question=f"q{i}", answer=f"a{i}")


# --- The store --------------------------------------------------------------------


def test_store_satisfies_the_port():
    assert isinstance(InMemoryConversationStore(), ConversationStore)


def test_store_keeps_only_the_last_turns_oldest_first():
    store = InMemoryConversationStore(max_turns=3)
    for i in range(5):
        store.add("s", turn(i))
    assert store.history("s") == [turn(2), turn(3), turn(4)]
    assert store.history("other") == []


def test_store_forgets_a_silent_conversation():
    clock = Clock()
    store = InMemoryConversationStore(ttl_seconds=60, clock=clock)
    store.add("s", turn(1))
    clock.now = 59
    assert store.history("s") == [turn(1)]
    store.add("s", turn(2))  # activity resets the timer
    clock.now = 59 + 60
    assert store.history("s") == [turn(1), turn(2)]
    clock.now += 61
    assert store.history("s") == []
    assert len(store) == 0


def test_store_starts_over_when_adding_after_expiry():
    clock = Clock()
    store = InMemoryConversationStore(ttl_seconds=60, clock=clock)
    store.add("s", turn(1))
    clock.now = 100
    store.add("s", turn(2))
    assert store.history("s") == [turn(2)]


def test_store_memory_is_bounded():
    store = InMemoryConversationStore(max_sessions=2)
    store.add("a", turn(1))
    store.add("b", turn(1))
    store.history("a")  # reading does not count as activity...
    store.add("a", turn(2))  # ...writing does: "b" is now the least recently used
    store.add("c", turn(1))
    assert len(store) == 2
    assert store.history("b") == []
    assert store.history("a") == [turn(1), turn(2)]


# --- The assistant with memory -------------------------------------------------------


def chunk(name, lang="en"):
    return Chunk(
        id=f"{lang}/{name}.md#0",
        lang=lang,
        doc_title=name.title(),
        title=name.title(),
        text=f"{name} text",
        source_file=f"{lang}/{name}.md",
        section_text=f"whole {name} section",
    )


PETS, BREAKFAST = chunk("pets"), chunk("breakfast")


class KeywordRetriever:
    """Scores chunks by keywords in the query, like a tiny search engine."""

    def __init__(self):
        self.queries = []

    def retrieve(self, question, lang=None):
        self.queries.append(question)
        q = question.lower()
        results = []
        if "dog" in q:
            results.append(SearchResult(chunk=PETS, score=0.6))
        if "breakfast" in q:
            results.append(SearchResult(chunk=BREAKFAST, score=0.7))
        if "cost" in q:  # a vague word: weak match with everything
            results.append(SearchResult(chunk=BREAKFAST, score=0.1))
        return sorted(results, key=lambda r: r.score, reverse=True)


class SpyNotifier:
    def __init__(self, error=None):
        self.handoffs, self.error = [], error

    def notify(self, handoff):
        self.handoffs.append(handoff)
        if self.error:
            raise self.error


class WeddingAwareLLM(RecordingLLM):
    """Like Claude: no answer about weddings in a context about pets."""

    def generate(self, question, context, lang, history=()):
        super().generate(question, context, lang, history)
        return NO_ANSWER_MARKER if "wedding" in question.lower() else self.answer


def make(notifier=None):
    retriever, llm = KeywordRetriever(), WeddingAwareLLM(answer="An answer.")
    memory = InMemoryConversationStore()
    assistant = Assistant(
        retriever, llm, similarity_threshold=THRESHOLD, memory=memory, notifier=notifier
    )
    return assistant, retriever, llm, memory


def ask(assistant, text, session="web:1"):
    return assistant.answer_question(AssistantRequest(text=text, session_id=session))


def test_follow_up_question_finds_the_previous_topic():
    assistant, retriever, llm, _ = make()
    ask(assistant, "Can I bring my dog?")
    reply = ask(assistant, "And how much does it cost?")

    assert not reply.needs_human_handoff  # alone it would score 0.1: below the threshold
    assert retriever.queries[-1] == "Can I bring my dog? And how much does it cost?"
    assert llm.calls[-1]["question"] == "And how much does it cost?"
    assert llm.calls[-1]["history"] == [Turn(question="Can I bring my dog?", answer="An answer.")]
    assert [s.title for s in reply.sources] == ["Pets"]


def test_clear_new_question_does_not_drag_the_previous_topic():
    assistant, retriever, llm, _ = make()
    ask(assistant, "Can I bring my dog?")
    reply = ask(assistant, "What time is breakfast?")
    # Both searches ran, but the new question's own (higher) score wins, and the context
    # keeps the usual size: the pets section is not dragged along.
    assert retriever.queries[-2:] == [
        "What time is breakfast?",
        "Can I bring my dog? What time is breakfast?",
    ]
    assert [c.source_file for c in llm.calls[-1]["context"]] == ["en/breakfast.md"]
    assert reply.sources[0].title == "Breakfast"


def test_merge_keeps_each_chunk_once_with_its_best_score():
    from app.core.assistant import _merge

    merged = _merge(
        [SearchResult(chunk=BREAKFAST, score=0.1)],
        [SearchResult(chunk=PETS, score=0.6), SearchResult(chunk=BREAKFAST, score=0.3)],
    )
    assert [(r.chunk.title, r.score) for r in merged] == [("Pets", 0.6), ("Breakfast", 0.3)]


def test_sessions_do_not_share_memory():
    assistant, retriever, llm, _ = make()
    ask(assistant, "Can I bring my dog?", session="web:1")
    ask(assistant, "And how much does it cost?", session="web:2")
    assert retriever.queries[-1] == "And how much does it cost?"
    assert len(llm.calls) == 1  # the second one was handed over: no history to help


def test_without_session_id_nothing_is_remembered():
    assistant, _, _, memory = make()
    assistant.answer_question(AssistantRequest(text="Can I bring my dog?"))
    assert len(memory) == 0


def test_handoff_is_remembered_too():
    assistant, _, _, memory = make()
    reply = ask(assistant, "Tell me a joke")
    assert reply.needs_human_handoff
    assert memory.history("web:1")[0].answer == reply.answer


# --- Notifying the hosts ---------------------------------------------------------------


def test_handoff_notifies_the_hosts_with_context():
    notifier = SpyNotifier()
    assert isinstance(notifier, HandoffNotifier)
    assistant, *_ = make(notifier)
    ask(assistant, "Can I bring my dog?", session="tg:12345")
    ask(assistant, "Do you organise weddings?", session="tg:12345")

    [handoff] = notifier.handoffs
    assert handoff.question == "Do you organise weddings?"
    assert handoff.session_id == "tg:12345"
    assert handoff.lang == "en"
    assert [t.question for t in handoff.history] == ["Can I bring my dog?"]


def test_answered_questions_do_not_notify():
    notifier = SpyNotifier()
    assistant, *_ = make(notifier)
    ask(assistant, "What time is breakfast?")
    assert notifier.handoffs == []


def test_failing_notifier_never_breaks_the_reply():
    assistant, *_ = make(SpyNotifier(error=RuntimeError("Telegram is down")))
    reply = ask(assistant, "Tell me a joke")
    assert reply.needs_human_handoff
