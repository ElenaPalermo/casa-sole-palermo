"""FastAPI application: the web server that hosts the channel adapters.

Run locally:
    uvicorn app.main:app --reload
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.adapters.relay import HostReplyRelay
from app.adapters.telegram.routes import TelegramState
from app.adapters.telegram.routes import router as telegram_router
from app.adapters.web.inbox import WebInbox
from app.adapters.web.rate_limit import RateLimiter
from app.adapters.web.routes import router as web_router
from app.adapters.whatsapp.routes import WhatsAppState
from app.adapters.whatsapp.routes import router as whatsapp_router
from app.bootstrap import build_assistant
from app.config import Settings, get_settings
from app.core.assistant import Assistant

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def create_app(settings: Settings | None = None, assistant: Assistant | None = None) -> FastAPI:
    """Build the app. Tests pass a ready (fake) assistant to skip loading the model."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logging.basicConfig(
            level=settings.log_level.upper(), format="%(levelname)s %(name)s: %(message)s"
        )
        if app.state.assistant is None:
            # Loaded once at startup, not on every request (the model takes a few seconds).
            app.state.assistant = build_assistant(settings)
        retriever = getattr(app.state.assistant, "retriever", None)
        store = getattr(retriever, "store", None)
        app.state.index_chunks = len(store) if store is not None else 0
        yield

    app = FastAPI(
        title="Casa Sole Palermo — FAQ assistant",
        description="Omnichannel RAG + LLM assistant for a fictional B&B (portfolio project).",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.assistant = assistant
    app.state.index_chunks = 0
    app.state.rate_limiter = RateLimiter(limit=settings.rate_limit_per_minute)
    # Polling for hosts' replies: every 15 s while waiting, so 4 a minute is normal.
    app.state.poll_limiter = RateLimiter(limit=30)
    app.state.web_inbox = WebInbox()
    app.state.whatsapp = WhatsAppState(settings)
    app.state.telegram = TelegramState(settings)
    # Hosts' replies from Telegram can reach a guest on any channel.
    app.state.telegram.relay = HostReplyRelay(
        app.state.telegram.client, app.state.whatsapp.client, app.state.web_inbox
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(web_router)
    app.include_router(whatsapp_router)
    app.include_router(telegram_router)
    # The site and the chat widget. Mounted last, so API routes and /docs take priority.
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
