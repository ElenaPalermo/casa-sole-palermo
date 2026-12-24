"""The part of a Telegram Bot API `Update` that the bot needs.

Telegram sends many update types (edited messages, channel posts, button
clicks...). We only read new messages; everything else is ignored.
Unknown fields are ignored too, so new Bot API fields never break parsing.
"""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


class User(BaseModel):
    id: int
    language_code: str | None = None


class Chat(BaseModel):
    id: int
    type: str  # "private", "group", "supergroup", "channel"


class RepliedMessage(BaseModel):
    """The message a user answered with "Reply" (only its text is needed)."""

    text: str | None = None


class Message(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    message_id: int
    chat: Chat
    sender: User | None = Field(default=None, alias="from")
    text: str | None = None
    reply_to_message: RepliedMessage | None = None


class Update(BaseModel):
    update_id: int
    message: Message | None = None


@dataclass(frozen=True)
class Incoming:
    """A message from a guest in a private chat, ready for the router."""

    update_id: int
    chat_id: int
    text: str | None  # None = photo, voice note, sticker...
    language_code: str | None
    replied_text: str | None = None  # text of the message answered with "Reply"


def extract_incoming(update: Update) -> Incoming | None:
    """Return the guest's message, or None if this update is not for the bot to answer."""
    msg = update.message
    # Only one-to-one chats: in a group the bot must not answer every message.
    if msg is None or msg.chat.type != "private":
        return None
    text = msg.text.strip() if msg.text else None
    return Incoming(
        update_id=update.update_id,
        chat_id=msg.chat.id,
        text=text or None,
        language_code=msg.sender.language_code if msg.sender else None,
        replied_text=msg.reply_to_message.text if msg.reply_to_message else None,
    )
