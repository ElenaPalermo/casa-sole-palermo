"""The heart of the core: answer a guest's question with RAG + LLM.

question -> retrieve chunks -> threshold check -> LLM -> NO_ANSWER check -> reply

With a session id the assistant also remembers the last turns (follow-up questions)
and, when it hands a question over, tells the hosts through the HandoffNotifier port.
"""

import logging
from typing import Protocol

from app.core.interfaces import (
    NO_ANSWER_MARKER,
    ConversationStore,
    HandoffNotifier,
    LLMError,
    LLMProvider,
)
from app.core.language import detect_language
from app.core.models import (
    AssistantReply,
    AssistantRequest,
    Chunk,
    Handoff,
    Lang,
    SearchResult,
    Source,
    Turn,
)
from app.core.prompts import HANDOFF_MESSAGES

logger = logging.getLogger(__name__)

SNIPPET_LENGTH = 180
# A section is shown as a source only if its score is close to the best one.
SOURCE_SCORE_MARGIN = 0.08


class SupportsRetrieve(Protocol):
    def retrieve(self, question: str, lang: Lang | None = None) -> list[SearchResult]: ...


def _snippet(text: str, limit: int = SNIPPET_LENGTH) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "…"


def _merge(*result_lists: list[SearchResult]) -> list[SearchResult]:
    """Combine several searches: every chunk once, with its best score, best first."""
    best: dict[str, SearchResult] = {}
    for results in result_lists:
        for r in results:
            if r.chunk.id not in best or r.score > best[r.chunk.id].score:
                best[r.chunk.id] = r
    return sorted(best.values(), key=lambda r: r.score, reverse=True)


def _one_per_section(results: list[SearchResult]) -> list[SearchResult]:
    """Keep the best-scoring chunk of every section (results are sorted best first)."""
    seen: set[tuple[str, str]] = set()
    unique: list[SearchResult] = []
    for r in results:
        key = (r.chunk.source_file, r.chunk.title)
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


class Assistant:
    def __init__(
        self,
        retriever: SupportsRetrieve,
        llm: LLMProvider,
        similarity_threshold: float,
        max_sources: int = 3,
        memory: ConversationStore | None = None,
        notifier: HandoffNotifier | None = None,
    ) -> None:
        self.retriever = retriever
        self.llm = llm
        self.similarity_threshold = similarity_threshold
        self.max_sources = max_sources
        self.memory = memory
        self.notifier = notifier

    def answer_question(self, req: AssistantRequest) -> AssistantReply:
        """The single public entry point of the core."""
        history = self._history(req)
        reply = self._answer(req, history)
        if self.memory is not None and req.session_id:
            self.memory.add(req.session_id, Turn(question=req.text, answer=reply.answer))
        return reply

    def _history(self, req: AssistantRequest) -> list[Turn]:
        if self.memory is None or not req.session_id:
            return []
        return self.memory.history(req.session_id)

    def _search(self, question: str, lang: Lang, history: list[Turn]) -> list[SearchResult]:
        """Search the guide; in a conversation also together with the previous question.

        Measured with the real model: "How much does it cost?" alone scores 0.3-0.4 on
        unrelated sections, "Can I bring my dog? How much does it cost?" finds the pets
        section at 0.56. A clear new question still wins with its own, higher score.
        The merged list keeps the usual number of results, so the context does not grow.
        """
        results = self.retriever.retrieve(question, lang)
        if not history:
            return results
        combined = f"{history[-1].question} {question}"
        return _merge(results, self.retriever.retrieve(combined, lang))[: len(results)]

    def _answer(self, req: AssistantRequest, history: list[Turn]) -> AssistantReply:
        # Answer in the language of the question; if unsure, in the language of the request.
        reply_lang = detect_language(req.text) or req.lang
        # Search the guide in the same language, so the sources match the answer.
        results = self._search(req.text, reply_lang, history)
        relevant = _one_per_section([r for r in results if r.score >= self.similarity_threshold])

        if not relevant:  # (a) nothing similar enough in the knowledge base
            best = round(results[0].score, 3) if results else None
            logger.info("Handoff: best score %s below threshold", best)
            return self._handoff(req, reply_lang, history)

        # Small-to-big: we searched small pieces, the LLM gets their whole sections.
        context = [r.chunk.model_copy(update={"text": r.chunk.full_text}) for r in relevant]
        try:
            answer = self.llm.generate(req.text, context, reply_lang, history=history)
        except LLMError:
            logger.exception("LLM failed without fallback")
            return self._handoff(req, reply_lang, history)

        if NO_ANSWER_MARKER in answer:  # (b) the LLM found no answer in the context
            logger.info("Handoff: LLM returned %s", NO_ANSWER_MARKER)
            return self._handoff(req, reply_lang, history)

        return AssistantReply(answer=answer.strip(), sources=self._sources(relevant))

    def _handoff(self, req: AssistantRequest, lang: Lang, history: list[Turn]) -> AssistantReply:
        if self.notifier is not None:
            handoff = Handoff(
                question=req.text, lang=lang, session_id=req.session_id, history=tuple(history)
            )
            try:
                self.notifier.notify(handoff)
            except Exception:  # a failed notification must never break the guest's reply
                logger.exception("Could not notify the hosts")
        return AssistantReply(answer=HANDOFF_MESSAGES[lang], needs_human_handoff=True)

    def _sources(self, relevant: list[SearchResult]) -> list[Source]:
        best = relevant[0].score
        close = [r for r in relevant if r.score >= best - SOURCE_SCORE_MARGIN]
        return [self._to_source(r.chunk) for r in close[: self.max_sources]]

    @staticmethod
    def _to_source(chunk: Chunk) -> Source:
        title = chunk.title
        if chunk.title != chunk.doc_title:
            title = f"{chunk.doc_title} — {chunk.title}"
        # The snippet is the piece that matched, not the whole section.
        return Source(title=title, snippet=_snippet(chunk.text))
