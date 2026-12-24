"""Hosts reply to a guest from the Telegram notification (fast, no network)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.relay import (
    DRY_RUN,
    FAILED,
    NO_REF,
    QUEUED_WEB,
    SENT,
    GuestRef,
    HostReplyRelay,
    format_ref,
    parse_ref,
)
from app.adapters.telegram.client import TelegramClient
from app.adapters.telegram.notifier import format_handoff
from app.adapters.telegram.routes import SECRET_HEADER
from app.adapters.web.inbox import WebInbox
from app.adapters.whatsapp.client import WhatsAppClient
from app.config import Settings
from app.core.models import Handoff
from app.main import create_app
from tests.test_telegram import SECRET, update
from tests.test_web_api import FakeAssistant

HOSTS = 6000


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class FakeTelegram:
    def __init__(self, sent=True, dry_run=False):
        self.calls, self.sent, self.dry_run = [], sent, dry_run

    def send_text(self, chat_id, text):
        self.calls.append((chat_id, text))
        return {"dry_run": self.dry_run, "sent": self.sent}


def make_relay(telegram=None, whatsapp_dry_run=True):
    settings = Settings(_env_file=None, whatsapp_dry_run=whatsapp_dry_run)
    inbox = WebInbox()
    telegram = telegram or FakeTelegram()
    return HostReplyRelay(telegram, WhatsAppClient(settings), inbox), telegram, inbox


# --- The reference line ------------------------------------------------------------


@pytest.mark.parametrize(
    ("session", "lang"),
    [("tg:123456789", "it"), ("wa:393330000001", "en"), ("web:3f2a9c1e-77b0-4d1c", "it")],
)
def test_reference_survives_the_round_trip(session, lang):
    ref = parse_ref(f"🔔 Domanda...\n\n{format_ref(session, lang)}")
    assert ref is not None
    assert (ref.session_id, ref.lang) == (session, lang)


@pytest.mark.parametrize("session", [None, "", "web:<script>", "web:a b", "x:123", "tg"])
def test_no_reference_for_unreachable_or_odd_sessions(session):
    assert format_ref(session, "en") is None


def test_parse_ref_ignores_texts_without_reference():
    assert parse_ref(None) is None
    assert parse_ref("What time is breakfast?") is None


def test_notification_ends_with_the_reference():
    text = format_handoff(Handoff(question="Matrimoni?", lang="it", session_id="tg:4242"))
    assert "Rispondi a questo messaggio" in text
    assert parse_ref(text) == GuestRef(channel="tg", guest_id="4242", lang="it")


# --- Delivery ------------------------------------------------------------------------


def test_reply_to_telegram_guest_is_sent_with_label_and_escaped():
    relay, telegram, _ = make_relay()
    confirmation = relay.deliver(GuestRef("tg", "4242", "it"), "Sì, <b>certo</b> & benvenuti!")
    assert confirmation == SENT.format(channel="Telegram")
    chat_id, text = telegram.calls[0]
    assert chat_id == 4242
    assert text.startswith("💬 <b>Risposta di Rosalia e Totò</b>\n")
    assert "&lt;b&gt;certo&lt;/b&gt; &amp; benvenuti!" in text


def test_failed_telegram_delivery_is_reported_to_the_hosts():
    relay, _, _ = make_relay(FakeTelegram(sent=False))
    assert relay.deliver(GuestRef("tg", "4242", "en"), "Hi") == FAILED


def test_odd_telegram_id_is_not_sent():
    relay, telegram, _ = make_relay()
    assert relay.deliver(GuestRef("tg", "abc", "en"), "Hi") == FAILED
    assert telegram.calls == []


def test_whatsapp_in_dry_run_is_reported_honestly():
    relay, _, _ = make_relay()
    assert relay.deliver(GuestRef("wa", "393330000001", "en"), "Hi") == DRY_RUN.format(
        channel="WhatsApp"
    )


def test_whatsapp_real_sending_uses_the_whatsapp_client():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={})

    settings = Settings(
        _env_file=None,
        whatsapp_dry_run=False,
        whatsapp_access_token="t",
        whatsapp_phone_number_id="1",
    )
    whatsapp = WhatsAppClient(settings, http=httpx.Client(transport=httpx.MockTransport(handler)))
    relay = HostReplyRelay(FakeTelegram(), whatsapp, WebInbox())
    assert relay.deliver(GuestRef("wa", "393330000001", "en"), "Hi") == SENT.format(
        channel="WhatsApp"
    )
    assert b"Reply from Rosalia" in calls[0].content


def test_reply_to_website_guest_waits_in_the_inbox():
    relay, _, inbox = make_relay()
    assert relay.deliver(GuestRef("web", "abc-1", "it"), "Ciao!") == QUEUED_WEB
    assert inbox.take("web:abc-1") == ["Ciao!"]
    assert inbox.take("web:abc-1") == []  # taken once


# --- The inbox -------------------------------------------------------------------------


def test_inbox_expires_and_is_bounded():
    clock = Clock()
    inbox = WebInbox(ttl_seconds=60, max_sessions=2, clock=clock)
    inbox.put("web:a", "1")
    inbox.put("web:b", "1")
    inbox.put("web:c", "1")  # full: dropped
    assert len(inbox) == 2
    clock.now = 61
    assert inbox.take("web:a") == []  # too old
    inbox.put("web:c", "fresh")  # old boxes are cleaned up first
    assert inbox.take("web:c") == ["fresh"]


def test_inbox_keeps_the_last_ten_replies():
    inbox = WebInbox()
    for i in range(15):
        inbox.put("web:a", str(i))
    assert inbox.take("web:a") == [str(i) for i in range(5, 15)]


# --- End to end through the Telegram webhook ------------------------------------------------


def make_app(**overrides):
    settings = Settings(
        _env_file=None, telegram_webhook_secret=SECRET, telegram_hosts_chat_id=HOSTS, **overrides
    )
    assistant = FakeAssistant()
    return TestClient(create_app(settings=settings, assistant=assistant)), assistant


def hosts_reply(text, replied_text, chat_id=HOSTS, update_id=1):
    payload = update(text, update_id=update_id, reply_to_message={"text": replied_text})
    payload["message"]["chat"]["id"] = chat_id
    return payload


def post(client, payload):
    return client.post("/webhooks/telegram", json=payload, headers={SECRET_HEADER: SECRET})


def test_hosts_reply_reaches_the_website_chat():
    client, assistant = make_app()
    notification = format_handoff(
        Handoff(question="Matrimoni?", lang="it", session_id="web:abc-123")
    )
    data = post(client, hosts_reply("Sì, scriveteci!", notification)).json()

    assert assistant.requests == []  # a human answer: no RAG, no LLM
    assert data["reply"]["payload"]["chat_id"] == HOSTS
    assert data["reply"]["payload"]["text"] == QUEUED_WEB

    replies = client.get("/api/chat/replies", params={"session_id": "abc-123"}).json()
    assert replies == {"replies": ["Sì, scriveteci!"]}
    assert client.get("/api/chat/replies", params={"session_id": "abc-123"}).json() == {
        "replies": []
    }


def test_hosts_reply_without_reference_gets_a_hint():
    client, assistant = make_app()
    data = post(client, hosts_reply("Hello", "Ciao! I'm the virtual assistant...")).json()
    assert data["reply"]["payload"]["text"] == NO_REF
    assert assistant.requests == []


def test_reply_from_someone_else_is_a_normal_question():
    client, assistant = make_app()
    notification = format_handoff(Handoff(question="Q", lang="it", session_id="tg:4242"))
    post(client, hosts_reply("What time is breakfast?", notification, chat_id=555))
    assert assistant.requests[0].text == "What time is breakfast?"  # nothing was relayed


def test_hosts_plain_message_is_still_a_normal_question():
    client, assistant = make_app()
    payload = update("What time is breakfast?")
    payload["message"]["chat"]["id"] = HOSTS
    post(client, payload)
    assert len(assistant.requests) == 1


def test_replies_endpoint_validates_and_has_its_own_limit():
    client, _ = make_app()
    assert client.get("/api/chat/replies").status_code == 422
    assert client.get("/api/chat/replies", params={"session_id": "x" * 101}).status_code == 422

    client, _ = make_app()  # a fresh app: a fresh limiter
    codes = [
        client.get("/api/chat/replies", params={"session_id": "s"}).status_code for _ in range(31)
    ]
    assert codes[:30] == [200] * 30 and codes[30] == 429
    # The chat itself is not affected by polling.
    assert client.post("/api/chat", json={"message": "Hi"}).status_code == 200


def test_real_telegram_client_is_used_for_telegram_guests():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True})

    settings = Settings(_env_file=None, telegram_dry_run=False, telegram_bot_token="1:T")
    telegram = TelegramClient(settings, http=httpx.Client(transport=httpx.MockTransport(handler)))
    relay = HostReplyRelay(telegram, WhatsAppClient(Settings(_env_file=None)), WebInbox())
    assert relay.deliver(GuestRef("tg", "4242", "en"), "Hi") == SENT.format(channel="Telegram")
    assert b'"chat_id":4242' in calls[0].content
