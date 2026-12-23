"""Web adapter tests with a fake core (fast: no model, no LLM)."""

import pytest
from fastapi.testclient import TestClient

from app.adapters.web.rate_limit import RateLimiter
from app.config import Settings
from app.core.models import AssistantReply, Source
from app.main import create_app


class FakeAssistant:
    def __init__(self, reply=None):
        self.llm = type("LLM", (), {"name": "fake"})()
        self.requests = []
        self.reply = reply or AssistantReply(
            answer="Breakfast is from 8:00 to 10:30.",
            sources=[Source(title="Breakfast", snippet="Served from 8:00")],
        )

    def answer_question(self, req):
        self.requests.append(req)
        return self.reply


def make_client(**settings_overrides):
    settings = Settings(_env_file=None, **settings_overrides)
    assistant = FakeAssistant()
    client = TestClient(create_app(settings=settings, assistant=assistant))
    return client, assistant


@pytest.fixture
def client():
    with make_client()[0] as c:  # "with" runs the startup (lifespan)
        yield c


def test_chat_returns_assistant_reply(client):
    response = client.post("/api/chat", json={"message": "What time is breakfast?", "lang": "en"})
    assert response.status_code == 200
    assert response.json() == {
        "answer": "Breakfast is from 8:00 to 10:30.",
        "sources": [{"title": "Breakfast", "snippet": "Served from 8:00"}],
        "needs_human_handoff": False,
    }


def test_chat_translates_request_for_the_core():
    client, assistant = make_client()
    with client:
        client.post("/api/chat", json={"message": "  Ciao!  ", "lang": "it", "session_id": "s1"})
    req = assistant.requests[0]
    # Prefixed, so a web visitor cannot pick a Telegram or WhatsApp session ("tg:123").
    assert (req.text, req.lang, req.session_id) == ("Ciao!", "it", "web:s1")


def test_chat_without_session_id_has_no_session():
    client, assistant = make_client()
    with client:
        client.post("/api/chat", json={"message": "Hi"})
    assert assistant.requests[0].session_id is None


def test_lang_defaults_to_english():
    client, assistant = make_client()
    with client:
        client.post("/api/chat", json={"message": "Hi"})
    assert assistant.requests[0].lang == "en"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"message": ""},
        {"message": "   "},
        {"message": "Hi", "lang": "ru"},
        {"message": "Hi", "session_id": "x" * 101},
    ],
)
def test_invalid_requests_are_rejected(client, body):
    assert client.post("/api/chat", json=body).status_code == 422


def test_message_length_limit_is_configurable():
    client, assistant = make_client(max_message_length=10)
    with client:
        response = client.post("/api/chat", json={"message": "x" * 11})
    assert response.status_code == 422
    assert "max 10 characters" in response.json()["detail"]
    assert assistant.requests == []  # the core is never called


def test_rate_limit_returns_429_with_retry_after():
    client, assistant = make_client(rate_limit_per_minute=3)
    with client:
        codes = [client.post("/api/chat", json={"message": "Hi"}).status_code for _ in range(4)]
        last = client.post("/api/chat", json={"message": "Hi"})
    assert codes == [200, 200, 200, 429]
    assert int(last.headers["Retry-After"]) >= 1
    assert len(assistant.requests) == 3


def test_health(client):
    assert client.get("/health").json() == {
        "status": "ok",
        "llm_provider": "fake",
        "index_chunks": 0,
    }


def test_cors_allows_configured_origin_only():
    client, _ = make_client(cors_origins="https://casasole.example")
    preflight = {"Access-Control-Request-Method": "POST"}
    with client:
        ok = client.options(
            "/api/chat", headers={"Origin": "https://casasole.example", **preflight}
        )
        bad = client.options("/api/chat", headers={"Origin": "https://evil.example", **preflight})
    assert ok.headers.get("access-control-allow-origin") == "https://casasole.example"
    assert "access-control-allow-origin" not in bad.headers


def test_openapi_docs_are_available(client):
    assert client.get("/docs").status_code == 200
    assert "/api/chat" in client.get("/openapi.json").json()["paths"]


# --- RateLimiter unit tests (fake clock) -------------------------------------


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_rate_limiter_sliding_window():
    clock = FakeClock()
    limiter = RateLimiter(limit=2, window_seconds=60, clock=clock)
    assert limiter.check("ip") == 0
    clock.now += 10
    assert limiter.check("ip") == 0
    wait = limiter.check("ip")
    assert wait == pytest.approx(50)  # the first hit expires 60 s after it happened
    clock.now += 50
    assert limiter.check("ip") == 0


def test_rate_limiter_counts_clients_separately():
    limiter = RateLimiter(limit=1, clock=FakeClock())
    assert limiter.check("a") == 0
    assert limiter.check("b") == 0
    assert limiter.check("a") > 0


def test_rate_limiter_forgets_idle_clients():
    clock = FakeClock()
    limiter = RateLimiter(limit=1, window_seconds=60, clock=clock)
    for i in range(1000):
        limiter.check(f"ip{i}")
    clock.now += 61
    limiter.check("new")
    assert len(limiter._hits) == 1


# --- Real client IP behind a proxy ---------------------------------------------------


def test_spoofed_forwarded_for_does_not_bypass_rate_limit():
    """Cloud Run appends the real IP; a client-written first entry must be ignored."""
    client, _ = make_client(rate_limit_per_minute=2, trusted_proxy_hops=1)
    with client:
        codes = [
            client.post(
                "/api/chat",
                json={"message": "Hi"},
                headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"},
            ).status_code
            for i in range(3)
        ]
    assert codes == [200, 200, 429]


def test_different_real_ips_have_separate_limits():
    client, _ = make_client(rate_limit_per_minute=1, trusted_proxy_hops=1)
    with client:
        first = client.post(
            "/api/chat", json={"message": "Hi"}, headers={"X-Forwarded-For": "1.1.1.1"}
        )
        other = client.post(
            "/api/chat", json={"message": "Hi"}, headers={"X-Forwarded-For": "2.2.2.2"}
        )
    assert (first.status_code, other.status_code) == (200, 200)


def test_forwarded_for_is_ignored_without_trusted_proxy():
    """Local run: nobody adds the header for us, so it can't be trusted at all."""
    client, _ = make_client(rate_limit_per_minute=1)
    with client:
        codes = [
            client.post(
                "/api/chat", json={"message": "Hi"}, headers={"X-Forwarded-For": f"9.9.9.{i}"}
            ).status_code
            for i in range(2)
        ]
    assert codes == [200, 429]
