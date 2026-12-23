"""FallbackLLMProvider: try the primary provider, use the fallback if it fails.

Keeps the demo alive when the API key is wrong, the budget is exhausted or the
network is down: the guest still gets an answer (from the Mock provider).
"""

import logging
from collections.abc import Sequence

from app.core.interfaces import LLMError, LLMProvider
from app.core.models import Chunk, Lang, Turn

logger = logging.getLogger(__name__)


class FallbackLLMProvider:
    def __init__(self, primary: LLMProvider, fallback: LLMProvider) -> None:
        self.primary = primary
        self.fallback = fallback
        self.name = f"{primary.name}+{fallback.name}"

    def generate(
        self,
        question: str,
        context: Sequence[Chunk],
        lang: Lang,
        history: Sequence[Turn] = (),
    ) -> str:
        try:
            return self.primary.generate(question, context, lang, history)
        except LLMError as exc:
            logger.warning(
                "LLM provider %r failed (%s); using %r", self.primary.name, exc, self.fallback.name
            )
            return self.fallback.generate(question, context, lang, history)
