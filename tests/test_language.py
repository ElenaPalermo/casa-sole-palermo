import pytest

from app.core.language import detect_language


@pytest.mark.parametrize(
    "text",
    [
        "What time is breakfast?",
        "Can I bring my dog?",
        "Where can I park the car?",
        "Do you have a room for 4 people?",
        "Rent bikes?",  # no frequent words: decided by word endings
    ],
)
def test_english(text):
    assert detect_language(text) == "en"


@pytest.mark.parametrize(
    "text",
    [
        "A che ora è la colazione?",
        "Posso portare il cane?",
        "C'è il Wi-Fi?",
        "Dove posso parcheggiare la macchina?",
        "Quanto costa la tassa di soggiorno?",
        "Organizzate matrimoni?",  # no frequent words: decided by word endings
        "Noleggiate biciclette?",
    ],
)
def test_italian(text):
    assert detect_language(text) == "it"


@pytest.mark.parametrize("text", ["Wi-Fi?", "ZTL", "B&B", "ok", "12:30", ""])
def test_unsure_returns_none(text):
    assert detect_language(text) is None
