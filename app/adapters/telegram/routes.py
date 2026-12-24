"""Telegram adapter: Bot API webhook <-> core. Same core as the website and WhatsApp."""

import hmac
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.adapters.common import RecentIds
from app.adapters.relay import NO_REF, HostReplyRelay, parse_ref
from app.adapters.telegram.client import TelegramClient
from app.adapters.telegram.formatting import UNSUPPORTED_MESSAGE, format_reply, welcome_message
from app.adapters.telegram.schemas import Incoming, Update, extract_incoming
from app.adapters.web.rate_limit import RateLimiter
from app.config import Settings
from app.core.assistant import Assistant
from app.core.language import detect_language
from app.core.models import AssistantRequest, Lang

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks/telegram", tags=["telegram"])

# Telegram repeats the secret given to setWebhook in this header on every call.
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


class TelegramState:
    """Everything the Telegram route needs, created once at app startup."""

    def __init__(self, settings: Settings, client: TelegramClient | None = None) -> None:
        self.settings = settings
        self.client = client or TelegramClient(settings)
        self.relay: HostReplyRelay | None = None  # set in main.py: it needs every channel
        self.recent_ids = RecentIds()
        # Per chat: protects the LLM budget from one very chatty (or abusive) user.
        self.rate_limiter = RateLimiter(limit=settings.rate_limit_per_minute)


def get_state(request: Request) -> TelegramState:
    return request.app.state.telegram


def get_assistant(request: Request) -> Assistant:
    return request.app.state.assistant


def _check_secret(header: str | None, settings: Settings) -> None:
    secret = settings.telegram_webhook_secret
    if secret is None:
        if settings.telegram_dry_run and settings.app_env == "development":
            return  # local demo without a bot: allowed, nothing is sent anyway
        # On a public server anyone could post fake updates and spend LLM calls.
        logger.warning("TELEGRAM_WEBHOOK_SECRET is not set: refusing webhook calls")
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Webhook secret not configured.")
    if not header or not hmac.compare_digest(header, secret.get_secret_value()):
        logger.warning("Telegram webhook with a wrong secret token")
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Invalid secret token.")


def _user_lang(language_code: str | None) -> Lang:
    """Telegram app language ("it", "it-IT", "en"...): a hint when the text is unclear."""
    return "it" if language_code and language_code.lower().startswith("it") else "en"


def _handle(msg: Incoming, state: TelegramState, assistant: Assistant) -> dict[str, Any] | None:
    """Answer one guest message. Synchronous: runs in a worker thread."""
    client = state.client
    hint = _user_lang(msg.language_code)

    if msg.text is None:
        return client.send_text(msg.chat_id, UNSUPPORTED_MESSAGE)
    from_hosts = msg.chat_id == state.settings.telegram_hosts_chat_id
    if from_hosts and state.relay is not None and msg.replied_text is not None:
        # The hosts answered a notification with "Reply": forward their text to the guest.
        ref = parse_ref(msg.replied_text)
        confirmation = state.relay.deliver(ref, msg.text) if ref else NO_REF
        return client.send_text(msg.chat_id, confirmation)
    if msg.text.split("@")[0] == "/chatid":
        # Lets the hosts find the chat id for TELEGRAM_HOSTS_CHAT_ID. It is only their own id.
        return client.send_text(msg.chat_id, f"Chat ID: <code>{msg.chat_id}</code>")
    if msg.text.startswith("/"):
        # /start (first contact), /help or any other command: the welcome text, no LLM call.
        return client.send_text(msg.chat_id, welcome_message(hint))
    if state.rate_limiter.check(str(msg.chat_id)):
        logger.warning("Telegram rate limit exceeded, message ignored")
        return None

    text = msg.text[: state.settings.max_message_length]  # same limit as the website chat
    lang = detect_language(text) or hint
    client.send_typing(msg.chat_id)
    reply = assistant.answer_question(
        AssistantRequest(text=text, lang=lang, session_id=f"tg:{msg.chat_id}")
    )
    return client.send_text(msg.chat_id, format_reply(reply, lang))


@router.post("", summary="Incoming Telegram updates (Bot API webhook)")
async def receive_update(
    request: Request,
    state: Annotated[TelegramState, Depends(get_state)],
    assistant: Annotated[Assistant, Depends(get_assistant)],
) -> dict[str, Any]:
    _check_secret(request.headers.get(SECRET_HEADER), state.settings)
    try:
        update = Update.model_validate_json(await request.body())
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Invalid update.") from exc

    result: dict[str, Any] = {"status": "ok", "processed": 0}
    msg = extract_incoming(update)
    if msg is None:
        return result  # edited message, group chat, button click...: nothing to answer
    if not state.recent_ids.is_new(str(msg.update_id)):
        logger.info("Duplicate Telegram update %s ignored", msg.update_id)
        return result

    # The core and the HTTP calls are synchronous: run them in a worker thread.
    sent = await run_in_threadpool(_handle, msg, state, assistant)
    if sent is not None:
        result["processed"] = 1
        if state.client.dry_run:
            result["reply"] = sent  # shows what would have been sent
    # Always 200 OK: on errors Telegram would retry the same update again and again.
    return result
