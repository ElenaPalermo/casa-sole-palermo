"""WhatsApp adapter: Meta webhook <-> core. Same core as the website, different channel."""

import hmac
import logging
import threading
from collections import deque
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.adapters.web.rate_limit import RateLimiter
from app.adapters.whatsapp.client import WhatsAppClient
from app.adapters.whatsapp.formatting import UNSUPPORTED_MESSAGE, format_reply
from app.adapters.whatsapp.schemas import WebhookPayload, extract_messages
from app.adapters.whatsapp.signature import SIGNATURE_HEADER, is_valid_signature
from app.config import Settings
from app.core.assistant import Assistant
from app.core.language import detect_language
from app.core.models import MAX_QUESTION_LENGTH, AssistantRequest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks/whatsapp", tags=["whatsapp"])


class RecentIds:
    """Remembers the last N message ids. Meta may deliver the same message twice."""

    def __init__(self, size: int = 1000) -> None:
        self._order: deque[str] = deque(maxlen=size)
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def is_new(self, message_id: str) -> bool:
        with self._lock:
            if message_id in self._seen:
                return False
            if len(self._order) == self._order.maxlen:
                self._seen.discard(self._order[0])  # the oldest id is about to drop out
            self._order.append(message_id)
            self._seen.add(message_id)
            return True


class WhatsAppState:
    """Everything the WhatsApp routes need, created once at app startup."""

    def __init__(self, settings: Settings, client: WhatsAppClient | None = None) -> None:
        self.settings = settings
        self.client = client or WhatsAppClient(settings)
        self.recent_ids = RecentIds()
        # Per phone number: protects the LLM budget from one very chatty (or abusive) sender.
        self.rate_limiter = RateLimiter(limit=settings.rate_limit_per_minute)


def get_state(request: Request) -> WhatsAppState:
    return request.app.state.whatsapp


def get_assistant(request: Request) -> Assistant:
    return request.app.state.assistant


@router.get("", response_class=PlainTextResponse, summary="Webhook verification (Meta)")
def verify_webhook(
    state: Annotated[WhatsAppState, Depends(get_state)],
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> str:
    """Meta calls this once when the webhook URL is saved in the App Dashboard."""
    expected = state.settings.whatsapp_verify_token.get_secret_value()
    if mode == "subscribe" and token and challenge and hmac.compare_digest(token, expected):
        return challenge
    logger.warning("WhatsApp webhook verification failed")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verification failed.")


def _check_signature(body: bytes, header: str | None, settings: Settings) -> None:
    secret = settings.whatsapp_app_secret
    if secret is None:
        if settings.whatsapp_dry_run and settings.app_env == "development":
            return  # local demo without a Meta app: allowed, nothing is sent anyway
        # On a public server unsigned calls could be used to spend LLM calls: refuse them.
        logger.warning("WHATSAPP_APP_SECRET is not set: refusing unsigned webhook calls")
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Signature check not configured.")
    if not is_valid_signature(body, header, secret.get_secret_value()):
        logger.warning("WhatsApp webhook with an invalid signature")
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Invalid signature.")


@router.post("", summary="Incoming WhatsApp messages (Meta)")
async def receive_webhook(
    request: Request,
    state: Annotated[WhatsAppState, Depends(get_state)],
    assistant: Annotated[Assistant, Depends(get_assistant)],
) -> dict[str, Any]:
    # The signature is computed over the exact bytes, so read them before parsing JSON.
    body = await request.body()
    _check_signature(body, request.headers.get(SIGNATURE_HEADER), state.settings)
    try:
        payload = WebhookPayload.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Invalid webhook payload.") from exc

    texts, skipped = extract_messages(payload)
    replies: list[dict[str, Any]] = []

    for msg in skipped:
        if state.recent_ids.is_new(msg.message_id):
            replies.append(state.client.send_text(msg.sender, UNSUPPORTED_MESSAGE))

    for msg in texts:
        if not state.recent_ids.is_new(msg.message_id):
            logger.info("Duplicate WhatsApp message %s ignored", msg.message_id)
            continue
        if state.rate_limiter.check(msg.sender):
            logger.warning("WhatsApp rate limit exceeded, message ignored")
            continue
        lang = detect_language(msg.text) or "en"
        request_for_core = AssistantRequest(
            text=msg.text[:MAX_QUESTION_LENGTH], lang=lang, session_id=f"wa:{msg.sender}"
        )
        # The core is synchronous (embeddings + LLM): run it in a worker thread.
        reply = await run_in_threadpool(assistant.answer_question, request_for_core)
        replies.append(state.client.send_text(msg.sender, format_reply(reply, lang)))

    # Meta expects 200 OK quickly for every notification, including delivery statuses.
    result: dict[str, Any] = {"status": "ok", "processed": len(replies)}
    if state.client.dry_run:
        result["replies"] = replies  # shows what would have been sent
    return result
