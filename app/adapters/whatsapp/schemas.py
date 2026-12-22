"""The parts of Meta's webhook JSON that we need. Unknown fields are ignored.

Shape (simplified):
{
  "object": "whatsapp_business_account",
  "entry": [{"id": "...", "changes": [{"field": "messages", "value": {
      "messaging_product": "whatsapp",
      "messages": [{"from": "39333...", "id": "wamid...", "type": "text",
                    "text": {"body": "Hi!"}}],
      "statuses": [...]   # delivery receipts: ignored
  }}]}]
}
"""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class TextBody(_Model):
    body: str = ""


class Message(_Model):
    sender: str = Field(alias="from")
    id: str
    type: str
    text: TextBody | None = None


class ChangeValue(_Model):
    messaging_product: str | None = None
    messages: list[Message] = []


class Change(_Model):
    field: str = ""
    value: ChangeValue = ChangeValue()


class Entry(_Model):
    id: str = ""
    changes: list[Change] = []


class WebhookPayload(_Model):
    object: str = ""
    entry: list[Entry] = []


@dataclass(frozen=True)
class IncomingText:
    """A text message from a guest, ready for the core."""

    sender: str
    message_id: str
    text: str


@dataclass(frozen=True)
class SkippedMessage:
    """A message we can't answer (photo, voice note, location...)."""

    sender: str
    message_id: str
    type: str


def extract_messages(payload: WebhookPayload) -> tuple[list[IncomingText], list[SkippedMessage]]:
    """Split the payload into text messages and other (unsupported) messages."""
    texts: list[IncomingText] = []
    skipped: list[SkippedMessage] = []
    for entry in payload.entry:
        for change in entry.changes:
            if change.field != "messages":
                continue
            for msg in change.value.messages:
                body = msg.text.body.strip() if msg.text else ""
                if msg.type == "text" and body:
                    texts.append(IncomingText(msg.sender, msg.id, body))
                else:
                    skipped.append(SkippedMessage(msg.sender, msg.id, msg.type))
    return texts, skipped
