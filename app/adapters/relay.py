"""Hosts reply to a guest straight from the Telegram notification.

The notification carries a reference line, e.g. "Rif: tg:123456789 · it".
When the hosts use "Reply" on it, Telegram sends us their text together with
the original notification, so we know where to deliver it. Nothing has to be
stored on the server: replies work even after Cloud Run has scaled to zero.

The reply does not go through the core (no RAG, no LLM): it is a human answer.
"""

import logging
import re
from dataclasses import dataclass
from html import escape

from app.adapters.telegram.client import TelegramClient
from app.adapters.web.inbox import WebInbox
from app.adapters.whatsapp.client import WhatsAppClient
from app.core.models import Lang

logger = logging.getLogger(__name__)

REF_PATTERN = re.compile(r"Rif: (tg|wa|web):([A-Za-z0-9_-]{1,100}) · (en|it)")

_LABEL: dict[Lang, str] = {
    "en": "Reply from Rosalia and Totò",
    "it": "Risposta di Rosalia e Totò",
}

# Confirmations for the hosts (Italian, like the notifications).
SENT = "✅ Inviato all'ospite su {channel}."
QUEUED_WEB = (
    "✅ Inviato: l'ospite lo vedrà nella chat del sito, se è ancora aperta (entro 30 minuti)."
)
DRY_RUN = "ℹ️ {channel} è in modalità demo: il messaggio non è stato inviato davvero."
FAILED = "⚠️ Non sono riuscito a inviarlo (forse l'ospite ha bloccato il bot)."
NO_REF = "ℹ️ Per rispondere a un ospite, usa «Rispondi» su una notifica «Domanda per i proprietari»."


@dataclass(frozen=True)
class GuestRef:
    channel: str  # "tg", "wa" or "web"
    guest_id: str
    lang: Lang

    @property
    def session_id(self) -> str:
        return f"{self.channel}:{self.guest_id}"


def format_ref(session_id: str | None, lang: Lang) -> str | None:
    """The reference line for a notification, or None if the guest cannot be reached."""
    if not session_id:
        return None
    line = f"Rif: {session_id} · {lang}"
    return line if REF_PATTERN.fullmatch(line) else None


def parse_ref(notification_text: str | None) -> GuestRef | None:
    match = REF_PATTERN.search(notification_text or "")
    if match is None:
        return None
    channel, guest_id, lang = match.groups()
    return GuestRef(channel=channel, guest_id=guest_id, lang=lang)  # type: ignore[arg-type]


class HostReplyRelay:
    def __init__(self, telegram: TelegramClient, whatsapp: WhatsAppClient, inbox: WebInbox) -> None:
        self.telegram = telegram
        self.whatsapp = whatsapp
        self.inbox = inbox

    def deliver(self, ref: GuestRef, text: str) -> str:
        """Send the hosts' text to the guest. Returns the confirmation for the hosts."""
        label = _LABEL[ref.lang]
        if ref.channel == "web":
            self.inbox.put(ref.session_id, text)
            logger.info("Hosts reply queued for a website guest")
            return QUEUED_WEB
        if ref.channel == "tg":
            if not ref.guest_id.isdigit():
                return FAILED
            result = self.telegram.send_text(
                int(ref.guest_id), f"💬 <b>{label}</b>\n{escape(text, quote=False)}"
            )
            channel = "Telegram"
        else:
            result = self.whatsapp.send_text(ref.guest_id, f"💬 *{label}*\n{text}")
            channel = "WhatsApp"
        if result.get("dry_run"):
            return DRY_RUN.format(channel=channel)
        logger.info("Hosts reply sent via %s: %s", channel, result.get("sent"))
        return SENT.format(channel=channel) if result.get("sent") else FAILED
