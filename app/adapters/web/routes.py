"""Web adapter: HTTP <-> core. Thin on purpose: validate, translate, call the core."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.adapters.web.rate_limit import RateLimiter
from app.adapters.web.schemas import ChatRequest, HealthResponse
from app.config import Settings
from app.core.assistant import Assistant
from app.core.models import AssistantReply, AssistantRequest

logger = logging.getLogger(__name__)

router = APIRouter()


def get_assistant(request: Request) -> Assistant:
    return request.app.state.assistant


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def client_ip(request: Request, trusted_hops: int) -> str:
    """The guest's IP address, as seen by our own proxy.

    X-Forwarded-For is "ip1, ip2, ...": each proxy APPENDS the address it saw.
    The client can write anything at the start, so we count from the end:
    with 1 trusted proxy (Cloud Run) the last entry is the real address.
    """
    if trusted_hops:
        forwarded = request.headers.get("x-forwarded-for", "")
        hops = [part.strip() for part in forwarded.split(",") if part.strip()]
        if len(hops) >= trusted_hops:
            return hops[-trusted_hops]
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(request: Request) -> None:
    limiter: RateLimiter = request.app.state.rate_limiter
    settings: Settings = request.app.state.settings
    ip = client_ip(request, settings.trusted_proxy_hops)
    wait = limiter.check(ip)
    if wait:
        logger.warning("Rate limit exceeded for %s", ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many messages. Please wait a moment and try again.",
            headers={"Retry-After": RateLimiter.retry_after_header(wait)},
        )


@router.post(
    "/api/chat",
    response_model=AssistantReply,
    dependencies=[Depends(enforce_rate_limit)],
    summary="Ask the Casa Sole assistant a question",
)
def chat(
    body: ChatRequest,
    assistant: Annotated[Assistant, Depends(get_assistant)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AssistantReply:
    if len(body.message) > settings.max_message_length:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Message is too long (max {settings.max_message_length} characters).",
        )
    # Sync route: FastAPI runs it in a thread pool, so embedding + LLM calls don't block.
    # The prefix keeps web sessions apart from Telegram/WhatsApp ones: a website visitor
    # must not be able to send "tg:12345" and continue somebody else's conversation.
    session_id = f"web:{body.session_id}" if body.session_id else None
    req = AssistantRequest(text=body.message, lang=body.lang, session_id=session_id)
    return assistant.answer_question(req)


@router.get("/health", response_model=HealthResponse, summary="Liveness and configuration")
def health(request: Request) -> HealthResponse:
    assistant: Assistant = request.app.state.assistant
    return HealthResponse(
        status="ok",
        llm_provider=assistant.llm.name,
        index_chunks=request.app.state.index_chunks,
    )
