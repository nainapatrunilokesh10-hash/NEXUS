"""FastAPI application entrypoint for the NEXUS Research Intelligence Platform."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
from typing import Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging_config import configure_logging
from app.db.session import init_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize logging, storage directories, and database schema at startup."""
    settings = get_settings()
    configure_logging(debug=settings.DEBUG)
    init_db()
    logger.info("NEXUS backend startup complete (env=%s, version=%s).", settings.APP_ENV, settings.APP_VERSION)
    yield
    logger.info("NEXUS backend shutting down.")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "AI-powered research intelligence platform transforming multiple uploaded research "
            "papers into structured, evidence-backed knowledge, Research DNA fingerprints, "
            "cross-paper comparisons, knowledge graphs, and corpus-scoped research opportunities."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)
    application.include_router(api_router, prefix=settings.API_V1_PREFIX)

    @application.get("/", tags=["Root"], summary="API entry metadata")
    def root() -> Dict[str, str]:
        return {
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "docs": "/docs",
            "health": f"{settings.API_V1_PREFIX}/health",
        }

    return application


app = create_app()
