from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Make tests independent of the developer's real environment variables."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def test_safe_defaults_without_env_file():
    s = Settings(_env_file=None)
    assert s.llm_provider == "mock"
    assert s.whatsapp_dry_run is True
    assert s.anthropic_api_key is None


def test_env_variables_override_defaults(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("RETRIEVAL_TOP_K", "6")
    monkeypatch.setenv("WHATSAPP_DRY_RUN", "false")
    s = Settings(_env_file=None)
    assert s.llm_provider == "anthropic"
    assert s.retrieval_top_k == 6
    assert s.whatsapp_dry_run is False


def test_invalid_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "unknown")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_secrets_are_hidden_in_repr(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-very-secret")
    s = Settings(_env_file=None)
    assert "sk-very-secret" not in repr(s)
    assert s.anthropic_api_key.get_secret_value() == "sk-very-secret"


def test_cors_origin_list():
    s = Settings(_env_file=None, cors_origins="http://a.com, https://b.org ,")
    assert s.cors_origin_list == ["http://a.com", "https://b.org"]


def test_env_example_is_valid():
    """The .env.example template must always load without errors."""
    s = Settings(_env_file=ROOT / ".env.example")
    assert s.llm_provider == "mock"
    assert s.whatsapp_dry_run is True
    assert s.similarity_threshold == pytest.approx(0.45)
    # Empty keys in the template must mean "not set" (-> Mock LLM), not an empty key.
    assert s.anthropic_api_key is None
    assert s.whatsapp_app_secret is None


def test_empty_secret_env_var_is_none(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    assert Settings(_env_file=None).anthropic_api_key is None
