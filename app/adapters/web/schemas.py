"""HTTP formats of the web chat API."""

from pydantic import BaseModel, ConfigDict, Field

from app.core.models import MAX_QUESTION_LENGTH, Lang


class ChatRequest(BaseModel):
    """Body of POST /api/chat, as sent by the site widget."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [{"message": "What time is breakfast?", "lang": "en", "session_id": "abc"}]
        },
    )

    # The stricter, configurable limit (MAX_MESSAGE_LENGTH) is checked in the route.
    message: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)
    lang: Lang = "en"
    session_id: str | None = Field(default=None, max_length=100)


class HostReplies(BaseModel):
    """Answers the hosts wrote from Telegram for this website chat, oldest first."""

    replies: list[str]


class HealthResponse(BaseModel):
    status: str
    llm_provider: str
    index_chunks: int
