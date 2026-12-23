"""DailyBudgetLLMProvider: at most N calls per day to a paid LLM.

When the limit is reached it raises LLMError, so FallbackLLMProvider switches
to the free Mock provider until the next day (UTC). This caps the cost of a
public demo even if someone sends many messages from many IP addresses.
"""

import logging
import threading
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime

from app.core.interfaces import LLMError, LLMProvider
from app.core.models import Chunk, Lang, Turn

logger = logging.getLogger(__name__)


def _utc_today() -> date:
    return datetime.now(UTC).date()


class DailyBudgetLLMProvider:
    def __init__(
        self,
        inner: LLMProvider,
        daily_limit: int,
        today: Callable[[], date] = _utc_today,  # injectable for tests
    ) -> None:
        self.inner = inner
        self.name = inner.name
        self.daily_limit = daily_limit
        self._today = today
        self._day = today()
        self._used = 0
        self._lock = threading.Lock()  # requests run in parallel threads

    @property
    def used_today(self) -> int:
        with self._lock:
            self._roll_over()
            return self._used

    def _roll_over(self) -> None:
        current = self._today()
        if current != self._day:
            self._day, self._used = current, 0

    def generate(
        self,
        question: str,
        context: Sequence[Chunk],
        lang: Lang,
        history: Sequence[Turn] = (),
    ) -> str:
        with self._lock:
            self._roll_over()
            if self._used >= self.daily_limit:
                raise LLMError(f"daily limit of {self.daily_limit} LLM calls reached")
            self._used += 1  # counted before the call: a failed call may still cost money
            if self._used == self.daily_limit:
                logger.warning(
                    "Daily LLM limit (%d) reached: Mock until tomorrow", self.daily_limit
                )
        return self.inner.generate(question, context, lang, history)
