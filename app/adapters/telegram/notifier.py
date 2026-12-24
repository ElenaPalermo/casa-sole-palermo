"""HandoffNotifier for Telegram: a message to the hosts' chat when the bot hands over.

The demo is public, so notifications are rate limited: otherwise anyone could
flood the hosts' phone. At most one per conversation every 10 minutes, and a
daily cap for all conversations together.

The message ends with a reference line ("Rif: tg:123 · it"): the hosts can
answer the guest by replying to it (see app/adapters/relay.py).
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from html import escape

from app.adapters.relay import format_ref
from app.adapters.telegram.client import TelegramClient
from app.core.models import Handoff

logger = logging.getLogger(__name__)

QUESTION_PREVIEW = 300  # characters of each question shown to the hosts

# Telegram puts the hosts' input field straight into "reply to this message" mode,
# so answering a guest is just: open the chat, type, send.
REPLY_MARKUP = {"force_reply": True, "input_field_placeholder": "Risposta per l'ospite…"}


def _utc_today() -> date:
    return datetime.now(UTC).date()


def channel_label(session_id: str | None) -> str:
    """Where the guest is writing from. Ids and phone numbers are masked."""
    channel, _, guest = (session_id or "").partition(":")
    masked = f" (***{guest[-3:]})" if len(guest) > 3 else ""
    if channel == "tg":
        return f"Telegram{masked}"
    if channel == "wa":
        return f"WhatsApp{masked}"
    if channel == "web":
        return "sito web"
    return "sconosciuto"


def _quote(text: str) -> str:
    short = text if len(text) <= QUESTION_PREVIEW else text[:QUESTION_PREVIEW] + "…"
    return f"«{escape(short, quote=False)}»"


def format_handoff(handoff: Handoff) -> str:
    """The hosts are Italian: the notification is in Italian (HTML parse mode)."""
    lines = [
        "🔔 <b>Domanda per i proprietari</b>",
        f"Canale: {channel_label(handoff.session_id)} · Lingua: {handoff.lang.upper()}",
        "",
        _quote(handoff.question),
    ]
    if handoff.history:
        lines += ["", "<i>Prima ha chiesto:</i>"]
        lines += [f"• {_quote(turn.question)}" for turn in handoff.history]
    ref = format_ref(handoff.session_id, handoff.lang)
    if ref:
        # The hosts see the full guest reference here: it is what lets them reply.
        lines += ["", "<i>Rispondi a questo messaggio per scrivere all'ospite.</i>", ref]
    return "\n".join(lines)


class TelegramHandoffNotifier:
    def __init__(
        self,
        client: TelegramClient,
        chat_id: int,
        per_session_seconds: float = 10 * 60,
        daily_limit: int = 30,
        clock: Callable[[], float] = time.monotonic,  # injectable for tests
        today: Callable[[], date] = _utc_today,
    ) -> None:
        self.client = client
        self.chat_id = chat_id
        self.per_session_seconds = per_session_seconds
        self.daily_limit = daily_limit
        self._clock = clock
        self._today = today
        self._day = today()
        self._sent_today = 0
        self._last_by_session: dict[str, float] = {}
        self._lock = threading.Lock()

    def _allowed(self, session_id: str | None) -> bool:
        now = self._clock()
        key = session_id or "anonymous"
        with self._lock:
            if self._today() != self._day:
                self._day, self._sent_today = self._today(), 0
                self._last_by_session.clear()
            if self._sent_today >= self.daily_limit:
                return False
            last = self._last_by_session.get(key)
            if last is not None and now - last < self.per_session_seconds:
                return False
            self._sent_today += 1
            self._last_by_session[key] = now
            return True

    def notify(self, handoff: Handoff) -> None:
        if not self._allowed(handoff.session_id):
            logger.info("Hosts notification skipped (rate limit)")
            return
        text = format_handoff(handoff)
        # Only when the guest can be reached (the text has a "Rif" line).
        markup = REPLY_MARKUP if format_ref(handoff.session_id, handoff.lang) else None
        self.client.send_text(self.chat_id, text, reply_markup=markup)
