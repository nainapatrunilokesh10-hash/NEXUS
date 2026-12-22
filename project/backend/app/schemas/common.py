"""Shared Pydantic v2 schemas for errors, status flags, and health diagnostics."""

from typing import Any, Dict

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Structured error body returned by all error handlers."""

    code: str
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """Envelope returned for all non-2xx API responses."""

    error: ErrorDetail


class HealthCapabilities(BaseModel):
    """Runtime availability flags for optional external services and libraries."""

    llm_configured: bool
    llm_provider: str
    ocr_enabled: bool
    ocr_binary_available: bool
    pdf_parser_installed: bool
    embedding_backend: str
    graph_backend: str


class HealthResponse(BaseModel):
    """Response schema for GET /api/v1/health."""

    status: str
    app_name: str
    version: str
    environment: str
    database_connected: bool
    database_dialect: str
    capabilities: HealthCapabilities
