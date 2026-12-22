"""Sending replies through the WhatsApp Cloud API (Meta Graph API).

In dry-run mode (the default) nothing leaves the server: the request that
*would* be sent is logged and returned, so the whole flow can be tested
without a Meta account.
"""

import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

GRAPH_URL = "https://graph.facebook.com"
MAX_TEXT_LENGTH = 4096  # WhatsApp limit for a text message body


class WhatsAppClient:
    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        self.dry_run = settings.whatsapp_dry_run
        self.api_version = settings.whatsapp_graph_api_version
        self.phone_number_id = settings.whatsapp_phone_number_id
        token = settings.whatsapp_access_token
        self._token = token.get_secret_value() if token else None
        self._http = http

        if not self.dry_run and not (self._token and self.phone_number_id):
            raise ValueError(
                "WHATSAPP_DRY_RUN=false needs WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID."
            )

    @property
    def url(self) -> str:
        phone_id = self.phone_number_id or "<PHONE_NUMBER_ID>"
        return f"{GRAPH_URL}/{self.api_version}/{phone_id}/messages"

    @staticmethod
    def build_payload(to: str, text: str) -> dict[str, Any]:
        return {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": text[:MAX_TEXT_LENGTH]},
        }

    def send_text(self, to: str, text: str) -> dict[str, Any]:
        """Send a text message. Returns a short report (also used in dry-run responses)."""
        payload = self.build_payload(to, text)
        if self.dry_run:
            logger.info("[dry-run] WhatsApp reply to %s: %r", _mask(to), text[:80])
            return {"dry_run": True, "url": self.url, "payload": payload}

        http = self._http or httpx.Client(timeout=10)
        try:
            response = http.post(
                self.url, json=payload, headers={"Authorization": f"Bearer {self._token}"}
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            # Never crash the webhook: Meta would retry and the guest would get duplicates.
            logger.error("WhatsApp send to %s failed: %s", _mask(to), exc)
            return {"dry_run": False, "sent": False}
        finally:
            if self._http is None:
                http.close()
        return {"dry_run": False, "sent": True}


def _mask(phone: str) -> str:
    """Phone numbers are personal data: keep only the last digits in logs."""
    return "***" + phone[-3:] if len(phone) > 3 else "***"
