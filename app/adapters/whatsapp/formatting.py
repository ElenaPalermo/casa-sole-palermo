"""Turn the core's reply into a plain WhatsApp text (no buttons, no HTML)."""

from app.core.models import AssistantReply, Lang

# Photos, voice notes, locations...: we don't know the guest's language yet, so both.
UNSUPPORTED_MESSAGE = (
    "Mi dispiace, posso leggere solo messaggi di testo: scrivimi la tua domanda.\n"
    "Sorry, I can only read text messages: please type your question."
)

_TEXTS: dict[Lang, dict[str, str]] = {
    "en": {
        "sources": "Sources",
        "handoff": "Rosalia or Totò will reply to you right here in this chat.",
    },
    "it": {
        "sources": "Fonti",
        "handoff": "Rosalia o Totò ti risponderanno proprio qui, in questa chat.",
    },
}


def format_reply(reply: AssistantReply, lang: Lang) -> str:
    texts = _TEXTS[lang]
    if reply.needs_human_handoff:
        return f"{reply.answer}\n\n{texts['handoff']}"
    if not reply.sources:
        return reply.answer
    titles = ", ".join(dict.fromkeys(s.title for s in reply.sources))  # unique, in order
    # WhatsApp formatting: _text_ is italic.
    return f"{reply.answer}\n\n_{texts['sources']}: {titles}_"
