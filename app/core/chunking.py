"""Split knowledge-base markdown files into small, self-contained chunks.

Each `## section` becomes one or more chunks. Long sections are split on
sentence boundaries, because the embedding model only reads ~128 tokens.
"""

import re
from pathlib import Path

from app.core.models import Chunk, Lang

# ~40 words ≈ 60-80 tokens: below the 128-token limit of the model and focused enough
# for short questions to match well (chosen by comparing 30/40/55 on real questions).
DEFAULT_MAX_WORDS = 40

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(«*])")
_MARKDOWN_EMPHASIS = re.compile(r"\*\*(.+?)\*\*")
_LIST_MARKER = re.compile(r"^\s*[-*]\s+", re.MULTILINE)


def _clean(text: str) -> str:
    """Drop markdown emphasis and list markers, collapse whitespace."""
    text = _LIST_MARKER.sub("", text)
    text = _MARKDOWN_EMPHASIS.sub(r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def split_into_pieces(text: str, max_words: int = DEFAULT_MAX_WORDS) -> list[str]:
    """Group whole sentences into pieces of at most ~max_words words.

    A single sentence longer than max_words is kept whole (never cut mid-sentence).
    """
    sentences = [s for s in _SENTENCE_END.split(_clean(text)) if s]
    pieces: list[str] = []
    current: list[str] = []
    current_words = 0
    for sentence in sentences:
        words = len(sentence.split())
        if current and current_words + words > max_words:
            pieces.append(" ".join(current))
            current, current_words = [], 0
        current.append(sentence)
        current_words += words
    if current:
        pieces.append(" ".join(current))
    return pieces


def _sections(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    """Return (document title, [(section title, section body), ...])."""
    doc_title = ""
    sections: list[tuple[str, list[str]]] = []
    for line in markdown.splitlines():
        if line.startswith("# "):
            doc_title = line[2:].strip()
        elif line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif line.startswith(">"):
            continue  # disclaimers ("fictional B&B") are not searchable facts
        else:
            if not sections:  # intro text before the first "##"
                sections.append((doc_title, []))
            sections[-1][1].append(line)
    return doc_title, [(title, "\n".join(body)) for title, body in sections]


def chunk_markdown(
    markdown: str, *, source_file: str, lang: Lang, max_words: int = DEFAULT_MAX_WORDS
) -> list[Chunk]:
    """Turn one markdown document into chunks."""
    doc_title, sections = _sections(markdown)
    chunks: list[Chunk] = []
    for section_title, body in sections:
        section_text = _clean(body)
        for piece in split_into_pieces(body, max_words):
            chunks.append(
                Chunk(
                    id=f"{source_file}#{len(chunks)}",
                    lang=lang,
                    doc_title=doc_title,
                    title=section_title,
                    text=piece,
                    source_file=source_file,
                    section_text=section_text,
                )
            )
    return chunks


def load_knowledge_base(kb_dir: str | Path, max_words: int = DEFAULT_MAX_WORDS) -> list[Chunk]:
    """Read every `<lang>/*.md` file of the knowledge base and chunk it."""
    kb_dir = Path(kb_dir)
    chunks: list[Chunk] = []
    for lang in ("en", "it"):
        for path in sorted((kb_dir / lang).glob("*.md")):
            chunks.extend(
                chunk_markdown(
                    path.read_text(encoding="utf-8"),
                    source_file=f"{lang}/{path.name}",
                    lang=lang,
                    max_words=max_words,
                )
            )
    if not chunks:
        raise FileNotFoundError(f"No markdown files found in {kb_dir}/en or {kb_dir}/it")
    return chunks
