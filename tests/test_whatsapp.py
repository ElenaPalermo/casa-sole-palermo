"""WhatsApp adapter: verification, signature, parsing, dry-run replies (fake core, fast)."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.whatsapp.client import WhatsAppClient
from app.adapters.whatsapp.formatting import UNSUPPORTED_MESSAGE, format_reply
from app.adapters.whatsapp.routes import RecentIds
from app.adapters.whatsapp.schemas import WebhookPayload, extract_messages
from app.adapters.whatsapp.signature import SIGNATURE_HEADER, is_valid_signature, sign
from app.config import Settings
from app.core.models import AssistantReply, Source
from app.main import create_app
from tests.test_web_api import FakeAssistant

URL = "/webhooks/whatsapp"
SECRET = "test-app-secret"


def message(text="What time is breakfast?", sender="393330000001", msg_id="wamid.1", type_="text"):
    msg = {"from": sender, "id": msg_id, "timestamp": "1766400000", "type": type_}
    if type_ == "text":
        msg["text"] = {"body": text}
    return msg


def webhook(*messages, statuses=None) -> dict:
    value = {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "390000000000", "phone_number_id": "123"},
        "contacts": [{"profile": {"name": "Guest"}, "wa_id": "393330000001"}],
        "messages": list(messages),
    }
    if statuses is not None:
        value = {"messaging_product": "whatsapp", "statuses": statuses}
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA_ID", "changes": [{"field": "messages", "value": value}]}],
    }


def make_client(reply=None, **overrides):
    settings = Settings(_env_file=None, **{"whatsapp_verify_token": "my-token", **overrides})
    assistant = FakeAssistant(reply)
    return TestClient(create_app(settings=settings, assistant=assistant)), assistant


def post_signed(client, payload, secret=SECRET):
    body = json.dumps(payload).encode()
    headers = {SIGNATURE_HEADER: sign(body, secret), "Content-Type": "application/json"}
    return client.post(URL, content=body, headers=headers)


@pytest.fixture
def signed():
    """App with an App Secret configured, like in production (still dry-run)."""
    client, assistant = make_client(whatsapp_app_secret=SECRET)
    with client:
        yield client, assistant


# --- GET: webhook verification ------------------------------------------------


def test_verification_returns_challenge():
    client, _ = make_client()
    params = {
        "hub.mode": "subscribe",
        "hub.verify_token": "my-token",
        "hub.challenge": "1158201444",
    }
    response = client.get(URL, params=params)
    assert response.status_code == 200
    assert response.text == "1158201444"


@pytest.mark.parametrize(
    "params",
    [
        {"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"},
        {"hub.mode": "unsubscribe", "hub.verify_token": "my-token", "hub.challenge": "1"},
        {"hub.mode": "subscribe", "hub.verify_token": "my-token"},
        {},
    ],
)
def test_verification_rejects_bad_requests(params):
    client, _ = make_client()
    assert client.get(URL, params=params).status_code == 403


# --- Signature ------------------------------------------------------------------


def test_signature_roundtrip():
    body = b'{"hello": "world"}'
    assert is_valid_signature(body, sign(body, SECRET), SECRET)
    assert not is_valid_signature(body, sign(body, "other-secret"), SECRET)
    assert not is_valid_signature(body + b" ", sign(body, SECRET), SECRET)
    assert not is_valid_signature(body, None, SECRET)
    assert not is_valid_signature(body, "md5=abc", SECRET)


def test_valid_signature_is_accepted(signed):
    client, assistant = signed
    response = post_signed(client, webhook(message()))
    assert response.status_code == 200
    assert len(assistant.requests) == 1


def test_wrong_or_missing_signature_is_rejected(signed):
    client, assistant = signed
    assert post_signed(client, webhook(message()), secret="attacker").status_code == 403
    assert client.post(URL, json=webhook(message())).status_code == 403
    assert assistant.requests == []  # the core (and the LLM budget) was never touched


def test_unsigned_calls_allowed_only_in_dry_run_demo():
    client, _ = make_client()  # no app secret, dry-run (local demo)
    assert client.post(URL, json=webhook(message())).status_code == 200

    real = Settings(
        _env_file=None,
        whatsapp_dry_run=False,
        whatsapp_access_token="token",
        whatsapp_phone_number_id="123",
    )
    with TestClient(create_app(settings=real, assistant=FakeAssistant())) as c:
        assert c.post(URL, json=webhook(message())).status_code == 403

    # Public demo server: dry-run, but production -> unsigned calls must not spend LLM calls.
    public, assistant = make_client(app_env="production")
    with public:
        assert public.post(URL, json=webhook(message())).status_code == 403
    assert assistant.requests == []


# --- Parsing --------------------------------------------------------------------


def test_extract_messages_splits_text_and_other_types():
    payload = WebhookPayload.model_validate(
        webhook(message("Ciao!"), message(msg_id="wamid.2", type_="image"))
    )
    texts, skipped = extract_messages(payload)
    assert [(t.sender, t.message_id, t.text) for t in texts] == [
        ("393330000001", "wamid.1", "Ciao!")
    ]
    assert [s.type for s in skipped] == ["image"]


def test_invalid_payload_is_400():
    client, _ = make_client()
    assert client.post(URL, content=b"not json").status_code == 400
    assert client.post(URL, json={"entry": "oops"}).status_code == 400


def test_delivery_statuses_are_acknowledged_and_ignored():
    client, assistant = make_client()
    statuses = [{"id": "wamid.1", "status": "delivered", "recipient_id": "393330000001"}]
    response = client.post(URL, json=webhook(statuses=statuses))
    assert response.status_code == 200
    assert response.json()["processed"] == 0
    assert assistant.requests == []


# --- Replies (dry-run) -----------------------------------------------------------


def test_text_message_gets_a_dry_run_reply():
    client, assistant = make_client()
    with client:
        data = client.post(URL, json=webhook(message("A che ora è la colazione?"))).json()

    req = assistant.requests[0]
    assert (req.text, req.lang, req.session_id) == (
        "A che ora è la colazione?",
        "it",
        "wa:393330000001",
    )
    assert data["processed"] == 1
    reply = data["replies"][0]
    assert reply["dry_run"] is True
    assert reply["url"].endswith("/v27.0/<PHONE_NUMBER_ID>/messages")
    payload = reply["payload"]
    assert payload["messaging_product"] == "whatsapp"
    assert payload["to"] == "393330000001"
    assert payload["type"] == "text"
    assert payload["text"]["body"].startswith("Breakfast is from 8:00 to 10:30.")
    assert "_Fonti: Breakfast_" in payload["text"]["body"]


def test_non_text_message_gets_a_polite_bilingual_reply():
    client, assistant = make_client()
    data = client.post(URL, json=webhook(message(type_="audio"))).json()
    assert data["replies"][0]["payload"]["text"]["body"] == UNSUPPORTED_MESSAGE
    assert assistant.requests == []


def test_duplicate_delivery_is_answered_once():
    client, assistant = make_client()
    client.post(URL, json=webhook(message()))
    data = client.post(URL, json=webhook(message())).json()  # Meta retried the same message
    assert data["processed"] == 0
    assert len(assistant.requests) == 1


def test_rate_limit_per_phone_number():
    client, assistant = make_client(rate_limit_per_minute=2)
    for i in range(3):
        client.post(URL, json=webhook(message(msg_id=f"wamid.{i}")))
    other = client.post(URL, json=webhook(message(sender="393330000002", msg_id="wamid.x")))
    assert len(assistant.requests) == 3  # 2 from the first guest + 1 from the second
    assert other.json()["processed"] == 1


def test_real_mode_does_not_expose_replies_in_response():
    settings = Settings(
        _env_file=None,
        whatsapp_dry_run=False,
        whatsapp_app_secret=SECRET,
        whatsapp_access_token="token",
        whatsapp_phone_number_id="123",
    )
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.out"}]})

    app = create_app(settings=settings, assistant=FakeAssistant())
    http = httpx.Client(transport=httpx.MockTransport(handler))
    app.state.whatsapp.client = WhatsAppClient(settings, http=http)
    with TestClient(app) as client:
        data = post_signed(client, webhook(message())).json()

    assert data == {"status": "ok", "processed": 1}
    assert str(sent[0].url) == "https://graph.facebook.com/v27.0/123/messages"
    assert sent[0].headers["Authorization"] == "Bearer token"


# --- Units ------------------------------------------------------------------------


def test_client_refuses_real_mode_without_credentials():
    with pytest.raises(ValueError, match="WHATSAPP_ACCESS_TOKEN"):
        WhatsAppClient(Settings(_env_file=None, whatsapp_dry_run=False))


def test_send_failure_does_not_crash():
    settings = Settings(
        _env_file=None,
        whatsapp_dry_run=False,
        whatsapp_access_token="token",
        whatsapp_phone_number_id="123",
    )
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert WhatsAppClient(settings, http=http).send_text("39333", "hi") == {
        "dry_run": False,
        "sent": False,
    }


def test_long_answers_are_cut_to_whatsapp_limit():
    payload = WhatsAppClient.build_payload("39333", "x" * 5000)
    assert len(payload["text"]["body"]) == 4096


def test_format_reply_handoff_and_sources():
    handoff = AssistantReply(answer="Sorry.", needs_human_handoff=True)
    assert format_reply(handoff, "en") == (
        "Sorry.\n\nRosalia or Totò will reply to you right here in this chat."
    )
    sources = [Source(title="Rooms", snippet="a"), Source(title="Rooms", snippet="b")]
    answer = AssistantReply(answer="Yes.", sources=sources)
    assert format_reply(answer, "en") == "Yes.\n\n_Sources: Rooms_"
    assert format_reply(AssistantReply(answer="Ok."), "it") == "Ok."


def test_recent_ids_forgets_oldest():
    ids = RecentIds(size=2)
    assert ids.is_new("a") and ids.is_new("b") and ids.is_new("c")
    assert ids.is_new("a")  # "a" was pushed out
    assert not ids.is_new("c")
