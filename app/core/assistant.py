"""The heart of the core: answer a guest's question with RAG + LLM.

question -> retrieve chunks -> threshold check -> LLM -> NO_ANSWER check -> reply
"""

import logging
from typing import Protocol

from app.core.interfaces import NO_ANSWER_MARKER, LLMError, LLMProvider
from app.core.language import detect_language
from app.core.models import AssistantReply, AssistantRequest, Chunk, Lang, SearchResult, Source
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
    ) -> None:
        self.retriever = retriever
        self.llm = llm
        self.similarity_threshold = similarity_threshold
        self.max_sources = max_sources

    def answer_question(self, req: AssistantRequest) -> AssistantReply:
        """The single public entry point of the core."""
        # Answer in the language of the question; if unsure, in the language of the request.
        reply_lang = detect_language(req.text) or req.lang
        # Search the knowledge base in the site/channel language: sources are shown in it.
        results = self.retriever.retrieve(req.text, req.lang)
        relevant = _one_per_section([r for r in results if r.score >= self.similarity_threshold])

        if not relevant:  # (a) nothing similar enough in the knowledge base
            best = round(results[0].score, 3) if results else None
            logger.info("Handoff: best score %s below threshold", best)
            return self._handoff(reply_lang)

        # Small-to-big: we searched small pieces, the LLM gets their whole sections.
        context = [r.chunk.model_copy(update={"text": r.chunk.full_text}) for r in relevant]
        try:
            answer = self.llm.generate(req.text, context, reply_lang)
        except LLMError:
            logger.exception("LLM failed without fallback")
            return self._handoff(reply_lang)

        if NO_ANSWER_MARKER in answer:  # (b) the LLM found no answer in the context
            logger.info("Handoff: LLM returned %s", NO_ANSWER_MARKER)
            return self._handoff(reply_lang)

        return AssistantReply(answer=answer.strip(), sources=self._sources(relevant))

    @staticmethod
    def _handoff(lang: Lang) -> AssistantReply:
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
