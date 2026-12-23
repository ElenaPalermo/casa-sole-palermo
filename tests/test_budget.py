"""Daily budget for the paid LLM: after N calls, the Mock answers until the next day."""

from datetime import date
from threading import Thread

from app.core.interfaces import LLMError
from app.core.llm import DailyBudgetLLMProvider, FallbackLLMProvider, MockLLMProvider
from app.core.models import Chunk

CONTEXT = [
    Chunk(
        id="1",
        lang="en",
        doc_title="Breakfast",
        title="Time",
        text="From 8 to 10:30.",
        source_file="x.md",
    )
]


class PaidLLM:
    name = "paid"

    def __init__(self):
        self.calls = 0

    def generate(self, question, context, lang, history=()):
        self.calls += 1
        return "paid answer"


class Clock:
    def __init__(self):
        self.day = date(2026, 12, 22)

    def __call__(self):
        return self.day


def test_stops_after_limit_and_resets_next_day():
    paid, clock = PaidLLM(), Clock()
    llm = DailyBudgetLLMProvider(paid, daily_limit=2, today=clock)
    assert llm.generate("q", CONTEXT, "en") == "paid answer"
    assert llm.generate("q", CONTEXT, "en") == "paid answer"
    try:
        llm.generate("q", CONTEXT, "en")
        raise AssertionError("expected LLMError")
    except LLMError as exc:
        assert "daily limit of 2" in str(exc)
    assert paid.calls == 2 and llm.used_today == 2

    clock.day = date(2026, 12, 23)
    assert llm.used_today == 0
    assert llm.generate("q", CONTEXT, "en") == "paid answer"


def test_with_fallback_the_guest_still_gets_an_answer():
    paid = PaidLLM()
    llm = FallbackLLMProvider(DailyBudgetLLMProvider(paid, daily_limit=1), MockLLMProvider())
    assert llm.generate("q", CONTEXT, "en") == "paid answer"
    second = llm.generate("q", CONTEXT, "en")
    assert "From 8 to 10:30." in second  # Mock quotes the guide
    assert paid.calls == 1


def test_zero_limit_never_calls_the_paid_llm():
    paid = PaidLLM()
    llm = FallbackLLMProvider(DailyBudgetLLMProvider(paid, daily_limit=0), MockLLMProvider())
    llm.generate("q", CONTEXT, "en")
    assert paid.calls == 0


def test_limit_holds_under_parallel_requests():
    paid = PaidLLM()
    llm = FallbackLLMProvider(DailyBudgetLLMProvider(paid, daily_limit=10), MockLLMProvider())
    threads = [Thread(target=llm.generate, args=("q", CONTEXT, "en")) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert paid.calls == 10
