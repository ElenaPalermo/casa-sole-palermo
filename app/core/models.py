"""Data models of the core.

These are the only shapes that cross the boundary between the core and the
channel adapters (web, Telegram, WhatsApp). They know nothing about HTTP or channels.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Lang = Literal["en", "it"]

# Hard upper bound for a question in the core. Channels may enforce a stricter limit.
MAX_QUESTION_LENGTH = 2000


class AssistantRequest(BaseModel):
    """A guest's question, already translated from the channel format."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    text: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)
    lang: Lang = "en"
    session_id: str | None = None


class Source(BaseModel):
    """A knowledge-base fragment that supports the answer (shown to the guest)."""

    title: str
    snippet: str


class AssistantReply(BaseModel):
    """The core's answer, to be translated back into the channel format."""

    answer: str
    sources: list[Source] = Field(default_factory=list)
    needs_human_handoff: bool = False


class Chunk(BaseModel):
    """A piece of a knowledge-base file that is embedded and searched."""

    model_config = ConfigDict(frozen=True)

    id: str  # e.g. "en/breakfast.md#2"
    lang: Lang
    doc_title: str  # document heading, e.g. "Breakfast"
    title: str  # section heading, e.g. "Breakfast time and place"
    text: str  # the small piece that is embedded and searched
    source_file: str  # e.g. "en/breakfast.md"
    # The whole section the piece comes from: given to the LLM ("small-to-big" retrieval).
    section_text: str = ""

    @property
    def full_text(self) -> str:
        return self.section_text or self.text

    def embedding_text(self) -> str:
        """Text that is embedded: headings give a short chunk its context."""
        heading = self.title if self.title == self.doc_title else f"{self.doc_title} — {self.title}"
        return f"{heading}: {self.text}"


class SearchResult(BaseModel):
    """A chunk found by the vector store, with its cosine similarity (-1..1)."""

    chunk: Chunk
    score: float


class Turn(BaseModel):
    """One question and its answer, remembered for follow-up questions."""

    model_config = ConfigDict(frozen=True)

    question: str
    answer: str


class Handoff(BaseModel):
    """A question the assistant could not answer: the hosts should be told about it."""

    model_config = ConfigDict(frozen=True)

    question: str
    lang: Lang
    session_id: str | None = None
    history: tuple[Turn, ...] = ()  # what the guest asked before, for context
