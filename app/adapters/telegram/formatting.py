"""Turn the core's reply into a Telegram message (HTML parse mode).

HTML is simpler to escape safely than MarkdownV2: only <, > and & matter.
Every text that comes from the guide or the LLM goes through html.escape.
"""

from html import escape

from app.core.models import AssistantReply, Lang

# Photos, voice notes, stickers...: answered in both languages.
UNSUPPORTED_MESSAGE = (
    "Mi dispiace, posso leggere solo messaggi di testo: scrivimi la tua domanda.\n"
    "Sorry, I can only read text messages: please type your question."
)

_TEXTS: dict[Lang, dict[str, str]] = {
    "en": {
        "sources": "Sources",
        "handoff": "You can also write to them directly: ciao@casasole-palermo.example",
        "welcome": (
            "Ciao! I'm the virtual assistant of <b>Casa Sole Palermo</b>, "
            "a B&amp;B in the historic centre of Palermo.\n\n"
            "Ask me anything about your stay, in English or Italian. For example:\n"
            "• What time is breakfast?\n"
            "• How do I get here from the airport?\n"
            "• Can I bring my dog?\n\n"
            "<i>Demo project: the B&amp;B is fictional.</i>"
        ),
    },
    "it": {
        "sources": "Fonti",
        "handoff": "Puoi anche scrivere loro direttamente: ciao@casasole-palermo.example",
        "welcome": (
            "Ciao! Sono l'assistente virtuale di <b>Casa Sole Palermo</b>, "
            "un B&amp;B nel centro storico di Palermo.\n\n"
            "Chiedimi tutto sul tuo soggiorno, in italiano o in inglese. Per esempio:\n"
            "• A che ora è la colazione?\n"
            "• Come arrivo dall'aeroporto?\n"
            "• Posso portare il cane?\n\n"
            "<i>Progetto dimostrativo: il B&amp;B è immaginario.</i>"
        ),
    },
}


def welcome_message(lang: Lang) -> str:
    return _TEXTS[lang]["welcome"]


def format_reply(reply: AssistantReply, lang: Lang) -> str:
    texts = _TEXTS[lang]
    answer = escape(reply.answer, quote=False)
    if reply.needs_human_handoff:
        return f"{answer}\n\n{escape(texts['handoff'], quote=False)}"
    if not reply.sources:
        return answer
    titles = ", ".join(dict.fromkeys(s.title for s in reply.sources))  # unique, in order
    return f"{answer}\n\n<i>{texts['sources']}: {escape(titles, quote=False)}</i>"
