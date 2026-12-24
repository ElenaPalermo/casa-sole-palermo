"""Sending replies through the Telegram Bot API.

In dry-run mode (the default) nothing leaves the server: the request that
*would* be sent is returned, so the flow can be tested without a bot.

The bot token is part of the URL (https://api.telegram.org/bot<token>/...),
so URLs and raw httpx errors must never be logged.
"""

import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)
# httpx logs every request URL at INFO level: that would put the token in the logs.
logging.getLogger("httpx").setLevel(logging.WARNING)

API_URL = "https://api.telegram.org"
MAX_TEXT_LENGTH = 4096  # Telegram limit for one message


class TelegramClient:
    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        self.dry_run = settings.telegram_dry_run
        token = settings.telegram_bot_token
        self._token = token.get_secret_value() if token else None
        self._http = http

        if not self.dry_run and not self._token:
            raise ValueError("TELEGRAM_DRY_RUN=false needs TELEGRAM_BOT_TOKEN.")

    @staticmethod
    def build_payload(
        chat_id: int, text: str, reply_markup: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text[:MAX_TEXT_LENGTH],
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return payload

    def send_text(
        self, chat_id: int, text: str, reply_markup: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Send a message. Returns a short report (also used in dry-run responses)."""
        payload = self.build_payload(chat_id, text, reply_markup)
        if self.dry_run:
            logger.info("[dry-run] Telegram reply: %r", text[:80])
            return {"dry_run": True, "method": "sendMessage", "payload": payload}
        return {"dry_run": False, "sent": self._call("sendMessage", payload)}

    def send_typing(self, chat_id: int) -> None:
        """Show "typing…" in the chat while the assistant thinks (best effort)."""
        if not self.dry_run:
            self._call("sendChatAction", {"chat_id": chat_id, "action": "typing"})

    def _call(self, method: str, payload: dict[str, Any]) -> bool:
        http = self._http or httpx.Client(timeout=10)
        try:
            response = http.post(f"{API_URL}/bot{self._token}/{method}", json=payload)
        except httpx.HTTPError as exc:
            # Never crash the webhook: Telegram would retry and the guest would get duplicates.
            logger.error("Telegram %s failed: %s", method, type(exc).__name__)
            return False
        finally:
            if self._http is None:
                http.close()
        if response.status_code != 200:
            # e.g. 403 when the guest has blocked the bot. Telegram's description has no token.
            description = _description(response)
            logger.error("Telegram %s failed: %s %s", method, response.status_code, description)
            return False
        return True


def _description(response: httpx.Response) -> str:
    try:
        return str(response.json().get("description", ""))[:200]
    except ValueError:
        return ""
