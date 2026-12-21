"""The site: files are served, every text exists in both languages, no unsafe HTML."""

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_web_api import FakeAssistant

STATIC = Path(__file__).resolve().parent.parent / "static"


def load_i18n() -> dict:
    source = (STATIC / "js" / "i18n.js").read_text(encoding="utf-8")
    return json.loads(source[source.index("{") : source.rindex("}") + 1])


I18N = load_i18n()


@pytest.fixture(scope="module")
def client():
    app = create_app(settings=Settings(_env_file=None), assistant=FakeAssistant())
    with TestClient(app) as c:
        yield c


def test_home_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    html = response.text
    assert 'id="chat-panel"' in html
    assert "Demo project" in html  # the "fictional B&B" banner


@pytest.mark.parametrize(
    "path",
    [
        "/css/style.css",
        "/js/i18n.js",
        "/js/app.js",
        "/js/chat.js",
        "/img/hero-palermo.svg",
        "/img/maiolica.svg",
        "/img/favicon.svg",
    ],
)
def test_assets_are_served(client, path):
    assert client.get(path).status_code == 200


def test_api_still_works_next_to_the_site(client):
    assert client.get("/health").status_code == 200
    assert client.get("/docs").status_code == 200


def test_both_languages_have_the_same_keys():
    assert set(I18N["en"]) == set(I18N["it"])


def test_no_empty_translations():
    empty = [f"{lang}:{key}" for lang, d in I18N.items() for key, v in d.items() if not v.strip()]
    assert not empty


def test_every_key_used_in_html_exists():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    used = set(re.findall(r'data-i18n(?:-[a-z-]+)?="([^"]+)"', html))
    assert used, "no data-i18n attributes found"
    assert used - set(I18N["en"]) == set()


def test_every_key_used_in_js_exists():
    js = (STATIC / "js" / "chat.js").read_text(encoding="utf-8")
    used = set(re.findall(r't\("([a-z0-9_.]+)"', js)) | set(re.findall(r'"(chat\.s\d)"', js))
    assert used - set(I18N["en"]) == set()


def test_placeholders_match_between_languages():
    for key, text in I18N["en"].items():
        assert set(re.findall(r"\{\w+\}", text)) == set(re.findall(r"\{\w+\}", I18N["it"][key])), (
            key
        )


def test_chat_widget_never_uses_inner_html():
    """Answers are inserted with textContent, so they can never run as HTML (XSS)."""
    for name in ("chat.js", "app.js"):
        assert "innerHTML" not in (STATIC / "js" / name).read_text(encoding="utf-8")


def test_handoff_suggestion_is_an_uncovered_topic():
    """The 4th suggestion demonstrates the 'pass to the host' flow."""
    assert "wedding" in I18N["en"]["chat.s4"].lower()
    kb = " ".join(
        p.read_text(encoding="utf-8").lower()
        for p in (STATIC.parent / "knowledge_base").rglob("*.md")
    )
    assert "wedding" not in kb and "matrimoni " not in kb
