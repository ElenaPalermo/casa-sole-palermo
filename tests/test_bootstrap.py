import numpy as np
import pytest

from app.bootstrap import build_llm, load_or_build_store
from app.config import Settings
from app.core.llm import DailyBudgetLLMProvider, FallbackLLMProvider, MockLLMProvider
from app.core.llm.claude import ClaudeProvider


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def test_mock_by_default():
    assert isinstance(build_llm(Settings(_env_file=None)), MockLLMProvider)


def test_anthropic_without_key_falls_back_to_mock(caplog):
    llm = build_llm(Settings(_env_file=None, llm_provider="anthropic"))
    assert isinstance(llm, MockLLMProvider)
    assert "ANTHROPIC_API_KEY is empty" in caplog.text


def test_anthropic_with_key_is_wrapped_in_fallback():
    settings = Settings(
        _env_file=None,
        llm_provider="anthropic",
        anthropic_api_key="sk-test",
        llm_max_tokens=250,
        llm_daily_limit=50,
    )
    llm = build_llm(settings)
    assert isinstance(llm, FallbackLLMProvider)
    assert isinstance(llm.primary, DailyBudgetLLMProvider)
    assert llm.primary.daily_limit == 50
    claude = llm.primary.inner
    assert isinstance(claude, ClaudeProvider)
    assert isinstance(llm.fallback, MockLLMProvider)
    assert claude.max_tokens == 250
    assert claude.model == "claude-haiku-5-5"


class CountingEmbedder:
    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        return np.ones((len(texts), 3), dtype=np.float32)


@pytest.fixture
def kb(tmp_path):
    (tmp_path / "kb" / "en").mkdir(parents=True)
    (tmp_path / "kb" / "it").mkdir()
    (tmp_path / "kb" / "en" / "a.md").write_text("# A\n\n## S\n\nSome text.\n", encoding="utf-8")
    return tmp_path


def settings_for(tmp_path, model="model-a"):
    return Settings(
        _env_file=None,
        knowledge_base_dir=str(tmp_path / "kb"),
        index_dir=str(tmp_path / "index"),
        embedding_model=model,
    )


def test_missing_index_is_built_and_saved(kb):
    embedder = CountingEmbedder()
    store = load_or_build_store(settings_for(kb), embedder)
    assert len(store) == 1 and embedder.calls == 1
    assert (kb / "index" / "vectors.npy").exists()


def test_existing_index_is_loaded_without_embedding(kb):
    load_or_build_store(settings_for(kb), CountingEmbedder())
    embedder = CountingEmbedder()
    load_or_build_store(settings_for(kb), embedder)
    assert embedder.calls == 0


def test_index_from_another_model_is_rebuilt(kb, caplog):
    load_or_build_store(settings_for(kb, "model-a"), CountingEmbedder())
    embedder = CountingEmbedder()
    store = load_or_build_store(settings_for(kb, "model-b"), embedder)
    assert embedder.calls == 1
    assert store.embedding_model == "model-b"
    assert "rebuilding" in caplog.text
