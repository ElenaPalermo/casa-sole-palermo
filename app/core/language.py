"""Tiny English/Italian language guesser (no dependencies).

Good enough to choose the language of a short guest question; when it is not
sure it returns None and the caller falls back to the language of the request.
"""

import re

from app.core.models import Lang

_ITALIAN_ACCENTS = re.compile(r"[àèéìòù]")
_WORD = re.compile(r"[a-zàèéìòù]+")

# Frequent words that exist in only one of the two languages.
_IT_WORDS = frozenset(
    "il lo la gli le un una uno di del della dei delle che è per non con come dove quando "
    "quanto quanti quale posso possiamo avete avere c ci sono si ha anche mi vi ti io noi "
    "voi grazie ciao buongiorno buonasera colazione camera prenotazione parcheggio cane".split()
)
_EN_WORDS = frozenset(
    "the an is are do does can could you your what where when how much many which there "
    "of to for my we our have has will would please thanks hello hi breakfast room "
    "booking parking dog with without".split()
)


def detect_language(text: str) -> Lang | None:
    """Return "en" or "it" if the text clearly looks like one of them, else None."""
    lowered = text.lower()
    words = _WORD.findall(lowered)
    it_score = sum(w in _IT_WORDS for w in words) + 2 * len(_ITALIAN_ACCENTS.findall(lowered))
    en_score = sum(w in _EN_WORDS for w in words)
    if it_score > en_score:
        return "it"
    if en_score > it_score:
        return "en"
    return _guess_by_word_endings(words)


def _guess_by_word_endings(words: list[str]) -> Lang | None:
    """Italian words almost always end in a vowel, English words often do not."""
    long_words = [w for w in words if len(w) >= 3]
    if len(long_words) < 2:
        return None
    vowel_ratio = sum(w[-1] in "aeiouàèéìòù" for w in long_words) / len(long_words)
    if vowel_ratio >= 0.8:
        return "it"
    if vowel_ratio <= 0.3:
        return "en"
    return None
