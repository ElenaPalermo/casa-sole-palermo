from pathlib import Path

import pytest

from app.core.chunking import chunk_markdown, load_knowledge_base, split_into_pieces

KB_DIR = Path(__file__).resolve().parent.parent / "knowledge_base"

SAMPLE = """# Breakfast

> Casa Sole is a fictional B&B.

Intro text before any section.

## Breakfast time

Breakfast is served from 8:00 to 10:30. It is served on the **roof terrace**.

## Gluten-free

- **Bread:** gluten-free bread on request.
- **Biscuits:** packed separately.
"""


class TestSplitIntoPieces:
    def test_short_text_is_one_piece(self):
        assert split_into_pieces("One. Two.", max_words=10) == ["One. Two."]

    def test_respects_max_words_and_keeps_whole_sentences(self):
        text = " ".join(f"Sentence number {i} is here." for i in range(10))  # 5 words each
        pieces = split_into_pieces(text, max_words=12)
        assert all(len(p.split()) <= 12 for p in pieces)
        assert all(p.endswith(".") for p in pieces)
        assert " ".join(pieces) == text  # nothing lost or duplicated

    def test_long_sentence_is_not_cut(self):
        long_sentence = "word " * 30 + "end."
        assert split_into_pieces(long_sentence, max_words=10) == [long_sentence.strip()]

    def test_empty_text(self):
        assert split_into_pieces("   \n ") == []


class TestChunkMarkdown:
    @pytest.fixture
    def chunks(self):
        return chunk_markdown(SAMPLE, source_file="en/breakfast.md", lang="en")

    def test_sections_become_chunks(self, chunks):
        assert [c.title for c in chunks] == ["Breakfast", "Breakfast time", "Gluten-free"]
        assert all(c.doc_title == "Breakfast" for c in chunks)

    def test_disclaimer_quote_is_skipped(self, chunks):
        assert not any("fictional" in c.text for c in chunks)

    def test_markdown_is_cleaned(self, chunks):
        assert "**" not in chunks[1].text and "roof terrace" in chunks[1].text
        assert chunks[2].text == "Bread: gluten-free bread on request. Biscuits: packed separately."

    def test_ids_are_unique_and_metadata_is_set(self, chunks):
        assert [c.id for c in chunks] == [f"en/breakfast.md#{i}" for i in range(3)]
        assert all(c.lang == "en" and c.source_file == "en/breakfast.md" for c in chunks)

    def test_embedding_text_contains_headings(self, chunks):
        assert chunks[1].embedding_text().startswith("Breakfast — Breakfast time: ")


@pytest.fixture(scope="module")
def kb_chunks():
    return load_knowledge_base(KB_DIR)


class TestRealKnowledgeBase:
    @pytest.fixture
    def chunks(self, kb_chunks):
        return kb_chunks

    def test_both_languages_have_the_same_files(self, chunks):
        files = {
            lang: {c.source_file.split("/")[1] for c in chunks if c.lang == lang}
            for lang in ("en", "it")
        }
        assert files["en"] == files["it"]
        assert len(files["en"]) == 9

    def test_ids_are_unique(self, chunks):
        assert len({c.id for c in chunks}) == len(chunks)

    def test_chunks_are_small_enough_for_the_model(self, chunks):
        # 128-token model limit ≈ 75-85 words; headings are included in the embedding text.
        assert max(len(c.embedding_text().split()) for c in chunks) <= 80

    def test_no_empty_chunks(self, chunks):
        assert all(c.text.strip() for c in chunks)


def test_empty_knowledge_base_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_knowledge_base(tmp_path)
