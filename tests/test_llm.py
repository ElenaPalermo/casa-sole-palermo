"""LLM providers. No real API calls: the Anthropic client is replaced by a fake."""

from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app.core.interfaces import NO_ANSWER_MARKER, LLMError, LLMProvider
from app.core.llm import FallbackLLMProvider, MockLLMProvider
from app.core.llm.claude import ClaudeProvider
from app.core.models import Chunk

CHUNK_IT = Chunk(
    id="it/house-rules.md#3",
    lang="it",
    doc_title="Regole della casa",
    title="Animali domestici",
    text="Gli animali di piccola taglia sono i benvenuti su richiesta.",
    source_file="it/house-rules.md",
)


# --- Mock -------------------------------------------------------------------


def test_mock_quotes_the_best_chunk_in_its_language():
    answer = MockLLMProvider().generate("Posso portare il cane?", [CHUNK_IT], "it")
    assert answer.startswith("Ecco cosa ho trovato")
    assert CHUNK_IT.text in answer


def test_mock_without_context_returns_marker():
    assert MockLLMProvider().generate("Anything?", [], "en") == NO_ANSWER_MARKER


# --- Fallback ---------------------------------------------------------------


class BrokenLLM:
    name = "broken"

    def generate(self, question, context, lang, history=()):
        raise LLMError("API is down")


def test_fallback_uses_primary_when_it_works():
    llm = FallbackLLMProvider(primary=MockLLMProvider(), fallback=BrokenLLM())
    assert CHUNK_IT.text in llm.generate("q", [CHUNK_IT], "it")


def test_fallback_switches_to_mock_when_primary_fails(caplog):
    llm = FallbackLLMProvider(primary=BrokenLLM(), fallback=MockLLMProvider())
    assert CHUNK_IT.text in llm.generate("q", [CHUNK_IT], "it")
    assert "API is down" in caplog.text
    assert isinstance(llm, LLMProvider)


# --- Claude (fake client) ---------------------------------------------------


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def make_claude(response=None, error=None):
    messages = FakeMessages(response, error)
    provider = ClaudeProvider(
        api_key="test",
        model="claude-haiku-5-5",
        max_tokens=300,
        client=SimpleNamespace(messages=messages),
    )
    return provider, messages


def reply(text, stop_reason="end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)]
    )


def test_claude_returns_text_and_sends_safe_parameters():
    provider, messages = make_claude(reply("  Sì, su richiesta.  "))
    assert provider.generate("Posso portare il cane?", [CHUNK_IT], "it") == "Sì, su richiesta."
    call = messages.calls[0]
    assert call["model"] == "claude-haiku-5-5"
    assert call["max_tokens"] == 300  # budget cap
    assert NO_ANSWER_MARKER in call["system"]
    assert "temperature" not in call  # rejected by the current API version
    user_content = call["messages"][0]["content"]
    assert CHUNK_IT.text in user_content and "Posso portare il cane?" in user_content


def test_claude_refusal_becomes_no_answer():
    provider, _ = make_claude(reply("", stop_reason="refusal"))
    assert provider.generate("q", [CHUNK_IT], "en") == NO_ANSWER_MARKER


def test_claude_empty_answer_becomes_no_answer():
    provider, _ = make_claude(SimpleNamespace(stop_reason="end_turn", content=[]))
    assert provider.generate("q", [CHUNK_IT], "en") == NO_ANSWER_MARKER


REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(cls, code):
    return cls("error", response=httpx2.Response(code, request=REQUEST), body=None)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (status_error(anthropic.AuthenticationError, 401), "invalid Anthropic API key"),
        (status_error(anthropic.RateLimitError, 429), "rate limit"),
        (status_error(anthropic.InternalServerError, 500), "error 500"),
        (anthropic.APIConnectionError(request=REQUEST), "cannot reach"),
        (anthropic.APITimeoutError(request=REQUEST), "cannot reach"),
    ],
)
def test_claude_api_errors_become_llm_error(error, message):
    provider, _ = make_claude(error=error)
    with pytest.raises(LLMError, match=message):
        provider.generate("q", [CHUNK_IT], "en")


def test_claude_failure_falls_back_to_mock():
    claude, _ = make_claude(error=anthropic.APIConnectionError(request=REQUEST))
    llm = FallbackLLMProvider(primary=claude, fallback=MockLLMProvider())
    assert CHUNK_IT.text in llm.generate("q", [CHUNK_IT], "it")


def test_claude_sends_history_before_the_new_question():
    from app.core.models import Turn

    provider, messages = make_claude(reply("10 euro a notte."))
    history = [Turn(question="Posso portare il cane? <b>", answer="Sì, i cani sono benvenuti.")]
    provider.generate("Quanto costa?", [CHUNK_IT], "it", history=history)

    sent = messages.calls[0]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert "Posso portare il cane? &lt;b&gt;" in sent[0]["content"]  # guest text is escaped
    assert sent[0]["content"].startswith("<question>")
    assert sent[1]["content"] == "Sì, i cani sono benvenuti."
    assert CHUNK_IT.text in sent[2]["content"] and "Quanto costa?" in sent[2]["content"]
    assert "Earlier messages" in messages.calls[0]["system"]


def test_wrappers_pass_history_to_the_inner_provider():
    from app.core.llm import DailyBudgetLLMProvider
    from app.core.models import Turn

    seen = []

    class Spy:
        name = "spy"

        def generate(self, question, context, lang, history=()):
            seen.append(list(history))
            return "ok"

    history = [Turn(question="q1", answer="a1")]
    llm = FallbackLLMProvider(primary=DailyBudgetLLMProvider(Spy(), daily_limit=5), fallback=Spy())
    llm.generate("q2", [CHUNK_IT], "it", history=history)
    FallbackLLMProvider(primary=BrokenLLM(), fallback=Spy()).generate("q2", [], "it", history)
    assert seen == [history, history]
