"""Telegram notifications to the hosts: text, masking, rate limits (fast, no network)."""

from datetime import date

from app.adapters.telegram.client import TelegramClient
from app.adapters.telegram.notifier import TelegramHandoffNotifier, channel_label, format_handoff
from app.bootstrap import build_notifier
from app.config import Settings
from app.core.models import Handoff, Turn


class Clock:
    def __init__(self):
        self.now, self.day = 0.0, date(2026, 12, 23)

    def __call__(self):
        return self.now

    def today(self):
        return self.day


class FakeClient:
    def __init__(self):
        self.sent = []

    def send_text(self, chat_id, text):
        self.sent.append((chat_id, text))
        return {"dry_run": True}


def make(**kwargs):
    clock, client = Clock(), FakeClient()
    notifier = TelegramHandoffNotifier(
        client, chat_id=999, clock=clock, today=clock.today, **kwargs
    )
    return notifier, client, clock


def handoff(session="web:abc", question="Organizzate matrimoni?", history=()):
    return Handoff(question=question, lang="it", session_id=session, history=history)


def test_channel_label_masks_ids():
    assert channel_label("tg:123456789") == "Telegram (***789)"
    assert channel_label("wa:393330000001") == "WhatsApp (***001)"
    assert channel_label("web:3f2a-uuid") == "sito web"
    assert channel_label(None) == "sconosciuto"
    assert channel_label("tg:12") == "Telegram"


def test_message_has_channel_question_and_history_escaped():
    text = format_handoff(
        handoff(
            session="tg:123456789",
            question="<b>Matrimoni</b>?",
            history=(Turn(question="Quanto costa la Zagara?", answer="..."),),
        )
    )
    assert "Domanda per i proprietari" in text
    assert "Canale: Telegram (***789) · Lingua: IT" in text
    assert "«&lt;b&gt;Matrimoni&lt;/b&gt;?»" in text
    assert "• «Quanto costa la Zagara?»" in text
    # The full reference is only on the "Rif" line: it lets the hosts reply to the guest.
    assert text.endswith("Rif: tg:123456789 · it")
    assert text.count("123456789") == 1


def test_long_question_is_shortened():
    text = format_handoff(handoff(question="x" * 1000))
    assert "x" * 300 + "…" in text and "x" * 301 not in text


def test_notification_goes_to_the_hosts_chat():
    notifier, client, _ = make()
    notifier.notify(handoff())
    assert client.sent[0][0] == 999
    assert "Organizzate matrimoni?" in client.sent[0][1]


def test_one_notification_per_conversation_every_10_minutes():
    notifier, client, clock = make()
    notifier.notify(handoff())
    notifier.notify(handoff())  # same conversation, right after: skipped
    notifier.notify(handoff(session="web:other"))  # another guest: sent
    clock.now = 10 * 60
    notifier.notify(handoff())
    assert len(client.sent) == 3


def test_daily_cap_resets_next_day():
    notifier, client, clock = make(daily_limit=2)
    for i in range(4):
        notifier.notify(handoff(session=f"web:{i}"))
    assert len(client.sent) == 2
    clock.day = date(2026, 12, 24)
    notifier.notify(handoff(session="web:0"))
    assert len(client.sent) == 3


def test_notifier_is_built_only_with_a_hosts_chat_id():
    assert build_notifier(Settings(_env_file=None)) is None
    notifier = build_notifier(Settings(_env_file=None, telegram_hosts_chat_id="777"))
    assert isinstance(notifier, TelegramHandoffNotifier)
    assert notifier.chat_id == 777
    assert isinstance(notifier.client, TelegramClient)
    assert build_notifier(Settings(_env_file=None, telegram_hosts_chat_id="")) is None
