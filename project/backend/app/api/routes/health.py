"""Health and runtime capability inspection endpoint."""

import importlib.util
import shutil

from fastapi import APIRouter

from app.core.config import get_settings
from app.db.session import check_db_connection, engine
from app.schemas.common import HealthCapabilities, HealthResponse

router = APIRouter(tags=["System Health"])


def _module_available(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def _detect_embedding_backend() -> str:
    has_st = _module_available("sentence_transformers")
    has_faiss = _module_available("faiss")
    if has_st and has_faiss:
        return "sentence_transformers+faiss"
    if has_st:
        return "sentence_transformers"
    if _module_available("sklearn"):
        return "tfidf_cosine_fallback"
    return "unavailable"


@router.get("/health", response_model=HealthResponse, summary="Check backend health and capabilities")
def get_health() -> HealthResponse:
    """Return database connectivity and runtime capability flags without exposing secrets."""
    settings = get_settings()
    db_ok = check_db_connection()

    pdf_installed = _module_available("fitz") or _module_available("pdfplumber")
    ocr_available = bool(shutil.which("tesseract")) and _module_available("pytesseract")
    graph_backend = "networkx" if _module_available("networkx") else "builtin_adjacency"

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        database_connected=db_ok,
        database_dialect=engine.dialect.name,
        capabilities=HealthCapabilities(
            llm_configured=settings.llm_configured,
            llm_provider=settings.LLM_PROVIDER if settings.llm_configured else "fallback_heuristic",
            ocr_enabled=settings.ENABLE_OCR_FALLBACK,
            ocr_binary_available=ocr_available,
            pdf_parser_installed=pdf_installed,
            embedding_backend=_detect_embedding_backend(),
            graph_backend=graph_backend,
        ),
    )
