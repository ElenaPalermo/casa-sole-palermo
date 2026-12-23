"""ClaudeProvider: the real LLM, via the official Anthropic SDK."""

import logging
from collections.abc import Sequence
from typing import Any

import anthropic

from app.core.interfaces import NO_ANSWER_MARKER, LLMError
from app.core.models import Chunk, Lang, Turn
from app.core.prompts import SYSTEM_PROMPT, build_messages

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"


class ClaudeProvider:
    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 400,
        timeout_seconds: float = 20,
        client: Any = None,  # injectable for tests
    ) -> None:
        self.model = model
        self.max_tokens = max_tokens  # hard cap on answer length = cost cap
        self._client = client or anthropic.Anthropic(
            api_key=api_key, timeout=timeout_seconds, max_retries=1
        )

    def generate(
        self,
        question: str,
        context: Sequence[Chunk],
        lang: Lang,
        history: Sequence[Turn] = (),
    ) -> str:
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=SYSTEM_PROMPT,
                # Short grounded FAQ answers need no extended reasoning: faster and cheaper.
                thinking={"type": "disabled"},
                output_config={"effort": "low"},
                # Earlier turns first, then the new question with its context.
                messages=build_messages(question, context, lang, history),
            )
        except anthropic.AuthenticationError as exc:
            raise LLMError("invalid Anthropic API key") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("Anthropic rate limit or budget exceeded") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic API error {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:  # includes timeouts
            raise LLMError("cannot reach the Anthropic API") from exc

        if response.stop_reason == "refusal":
            logger.info("Claude declined the request; handing off to the hosts")
            return NO_ANSWER_MARKER
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        return text or NO_ANSWER_MARKER
