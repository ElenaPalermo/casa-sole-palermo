"""MockLLMProvider: builds an answer from the retrieved chunks, without any API key.

Used in tests, in demo mode, and as a fallback when the real LLM is unavailable.
It cannot reason, so it simply quotes the best chunk (and ignores the history).
"""

from collections.abc import Sequence

from app.core.interfaces import NO_ANSWER_MARKER
from app.core.models import Chunk, Lang, Turn

_INTRO: dict[Lang, str] = {
    "en": "Here is what I found in our guest guide:",
    "it": "Ecco cosa ho trovato nella nostra guida per gli ospiti:",
}


class MockLLMProvider:
    name = "mock"

    def generate(
        self,
        question: str,
        context: Sequence[Chunk],
        lang: Lang,
        history: Sequence[Turn] = (),
    ) -> str:
        if not context:
            return NO_ANSWER_MARKER
        best = context[0]
        # Chunks are in the language of the searched knowledge base, so the intro matches it.
        return f"{_INTRO[best.lang]} {best.text}"
