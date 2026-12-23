"""Telegram adapter: secret check, parsing, commands, dry-run replies (fake core, fast)."""

import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.telegram.client import TelegramClient
from app.adapters.telegram.formatting import UNSUPPORTED_MESSAGE, format_reply, welcome_message
from app.adapters.telegram.routes import SECRET_HEADER
from app.adapters.telegram.schemas import Update, extract_incoming
from app.config import Settings
from app.core.models import AssistantReply, Source
from app.main import create_app
from tests.test_web_api import FakeAssistant

URL = "/webhooks/telegram"
SECRET = "test-webhook-secret"
TOKEN = "123456:TEST-TOKEN"


def update(text="What time is breakfast?", update_id=1, chat_type="private", lang="en", **extra):
    message = {
        "message_id": 10,
        "date": 1766400000,
        "chat": {"id": 555, "type": chat_type, "first_name": "Guest"},
        "from": {"id": 555, "is_bot": False, "first_name": "Guest", "language_code": lang},
        **extra,
    }
    if text is not None:
        message["text"] = text
    return {"update_id": update_id, "message": message}


def make_client(reply=None, **overrides):
    settings = Settings(_env_file=None, **overrides)
    assistant = FakeAssistant(reply)
    return TestClient(create_app(settings=settings, assistant=assistant)), assistant


@pytest.fixture
def secured():
    """App with a webhook secret, like in production (still dry-run)."""
    client, assistant = make_client(telegram_webhook_secret=SECRET)
    with client:
        yield client, assistant


def post(client, payload, secret=SECRET):
    return client.post(URL, json=payload, headers={SECRET_HEADER: secret})


# --- Secret token ---------------------------------------------------------------


@pytest.mark.parametrize("header", [None, "", "wrong-secret"])
def test_wrong_or_missing_secret_is_rejected(secured, header):
    client, assistant = secured
    headers = {} if header is None else {SECRET_HEADER: header}
    response = client.post(URL, json=update(), headers=headers)
    assert response.status_code == 403
    assert assistant.requests == []


def test_without_secret_allowed_only_in_local_dry_run():
    client, _ = make_client()  # development + dry-run: local demo with curl
    assert client.post(URL, json=update()).status_code == 200


@pytest.mark.parametrize(
    "overrides",
    [{"app_env": "production"}, {"telegram_dry_run": False, "telegram_bot_token": TOKEN}],
)
def test_without_secret_refused_on_public_server(overrides):
    client, assistant = make_client(**overrides)
    assert client.post(URL, json=update()).status_code == 403
    assert assistant.requests == []


def test_invalid_payload_is_400(secured):
    client, _ = secured
    response = client.post(
        URL, content=b"not json", headers={SECRET_HEADER: SECRET, "Content-Type": "text/plain"}
    )
    assert response.status_code == 400


# --- Messages -------------------------------------------------------------------


def test_question_goes_to_core_and_reply_is_returned_in_dry_run(secured):
    client, assistant = secured
    data = post(client, update("What time is breakfast?")).json()

    assert data["processed"] == 1
    req = assistant.requests[0]
    assert req.text == "What time is breakfast?"
    assert req.lang == "en"
    assert req.session_id == "tg:555"
    payload = data["reply"]["payload"]
    assert payload["chat_id"] == 555
    assert payload["parse_mode"] == "HTML"
    assert payload["text"].startswith("Breakfast is from 8:00 to 10:30.")
    assert "<i>Sources: Breakfast</i>" in payload["text"]


def test_italian_question_gets_italian_reply(secured):
    client, assistant = secured
    data = post(client, update("Posso portare il cane?", lang="en")).json()
    assert assistant.requests[0].lang == "it"
    assert "<i>Fonti: Breakfast</i>" in data["reply"]["payload"]["text"]


def test_app_language_is_used_when_text_is_unclear(secured):
    client, assistant = secured
    post(client, update("Wi-Fi?", lang="it-IT"))
    assert assistant.requests[0].lang == "it"


def test_long_question_is_cut_before_the_core(secured):
    client, assistant = secured
    post(client, update("a" * 5000))
    assert len(assistant.requests[0].text) <= 500


def test_chatid_command_returns_own_chat_id(secured):
    client, assistant = secured
    data = post(client, update("/chatid")).json()
    assert assistant.requests == []
    assert data["reply"]["payload"]["text"] == "Chat ID: <code>555</code>"


@pytest.mark.parametrize(("command", "lang"), [("/start", "en"), ("/help", "it")])
def test_commands_get_welcome_without_calling_the_core(secured, command, lang):
    client, assistant = secured
    data = post(client, update(command, lang=lang)).json()
    assert assistant.requests == []
    assert data["reply"]["payload"]["text"] == welcome_message(lang)


def test_photo_gets_polite_bilingual_reply(secured):
    client, assistant = secured
    data = post(client, update(text=None, photo=[{"file_id": "x"}])).json()
    assert assistant.requests == []
    assert data["reply"]["payload"]["text"] == UNSUPPORTED_MESSAGE


def test_duplicate_update_is_answered_once(secured):
    client, assistant = secured
    first = post(client, update(update_id=7)).json()
    second = post(client, update(update_id=7)).json()
    assert (first["processed"], second["processed"]) == (1, 0)
    assert len(assistant.requests) == 1


@pytest.mark.parametrize(
    "payload",
    [
        update(chat_type="group"),
        {"update_id": 3, "edited_message": update()["message"]},
        {"update_id": 4, "callback_query": {"id": "1"}},
    ],
    ids=["group", "edited", "callback"],
)
def test_updates_not_for_the_bot_are_acknowledged_and_ignored(secured, payload):
    client, assistant = secured
    response = post(client, payload)
    assert response.status_code == 200
    assert response.json()["processed"] == 0
    assert assistant.requests == []


def test_rate_limit_per_chat():
    client, assistant = make_client(telegram_webhook_secret=SECRET, rate_limit_per_minute=2)
    results = [post(client, update(update_id=i)).json()["processed"] for i in range(3)]
    assert results == [1, 1, 0]
    assert len(assistant.requests) == 2


# --- Formatting -------------------------------------------------------------------


def test_html_from_llm_or_guide_is_escaped():
    reply = AssistantReply(
        answer="Use <script>alert(1)</script> & enjoy",
        sources=[Source(title="Rules <b>", snippet="x")],
    )
    text = format_reply(reply, "en")
    assert "<script>" not in text
    assert "&lt;script&gt;" in text and "&amp; enjoy" in text
    assert "Rules &lt;b&gt;" in text


def test_handoff_adds_contact_line():
    reply = AssistantReply(answer="I'm sorry...", sources=[], needs_human_handoff=True)
    text = format_reply(reply, "it")
    assert text.startswith("I'm sorry...")
    assert "hello@casasolepalermo.example" in text
    assert "Fonti" not in text


def test_reply_without_sources_is_just_the_answer():
    assert format_reply(AssistantReply(answer="Ok", sources=[]), "en") == "Ok"


def test_extract_ignores_empty_text():
    msg = extract_incoming(Update.model_validate(update("   ")))
    assert msg is not None and msg.text is None


# --- Client (real sending, with a fake HTTP transport) ----------------------------


def real_client(handler):
    settings = Settings(_env_file=None, telegram_dry_run=False, telegram_bot_token=TOKEN)
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return TelegramClient(settings, http=http)


def test_client_sends_message_to_bot_api():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    client = real_client(handler)
    assert client.send_text(555, "Hi") == {"dry_run": False, "sent": True}
    client.send_typing(555)

    assert calls[0].url.path == f"/bot{TOKEN}/sendMessage"
    assert b'"chat_id":555' in calls[0].content
    assert calls[1].url.path == f"/bot{TOKEN}/sendChatAction"


def test_client_errors_do_not_crash_and_do_not_log_the_token(caplog):
    def handler(request):
        if request.url.path.endswith("sendMessage"):
            return httpx.Response(403, json={"ok": False, "description": "bot was blocked"})
        raise httpx.ConnectError("boom", request=request)

    client = real_client(handler)
    with caplog.at_level(logging.DEBUG):
        assert client.send_text(555, "Hi") == {"dry_run": False, "sent": False}
        client.send_typing(555)  # network error: swallowed

    assert "bot was blocked" in caplog.text
    assert TOKEN not in caplog.text
    assert "TEST-TOKEN" not in caplog.text


def test_client_needs_token_when_not_dry_run():
    with pytest.raises(ValueError, match="TELEGRAM_BOT_TOKEN"):
        TelegramClient(Settings(_env_file=None, telegram_dry_run=False))


def test_dry_run_client_never_calls_http():
    def handler(request):
        raise AssertionError("no HTTP call expected in dry-run")

    settings = Settings(_env_file=None)
    client = TelegramClient(settings, http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert client.send_text(1, "Hi")["dry_run"] is True
    client.send_typing(1)
