"""Pydantic v2 schemas for PDF upload, processing status, and extracted sections."""

from datetime import datetime
from typing import List

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ExtractionMode, ProcessingStatus


class ExtractedSectionResponse(BaseModel):
    """Single cleaned section extracted from an uploaded PDF."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    section_name: str
    content: str
    page_start: int | None
    page_end: int | None
    sequence_index: int
    char_count: int


class PaperSummaryResponse(BaseModel):
    """Compact paper metadata returned in library listings."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    original_filename: str
    file_size_bytes: int
    page_count: int
    is_scanned: bool
    ocr_applied: bool
    is_demo: bool
    title: str | None
    authors: List[str] = Field(default_factory=list)
    publication_year: int | None
    abstract: str | None
    status: ProcessingStatus
    progress_pct: int
    status_message: str | None
    error_message: str | None
    extraction_mode: ExtractionMode | None
    created_at: datetime
    updated_at: datetime


class PaperDetailResponse(PaperSummaryResponse):
    """Full paper record including extracted text sections."""

    sha256_hash: str
    sections: List[ExtractedSectionResponse] = Field(default_factory=list)


class PaperStatusResponse(BaseModel):
    """Lightweight polling response for processing progress."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    original_filename: str
    status: ProcessingStatus
    progress_pct: int
    status_message: str | None
    error_message: str | None
    page_count: int
    is_scanned: bool
    ocr_applied: bool
    updated_at: datetime


class PaperUploadItemResult(BaseModel):
    """Outcome for a single file within a batch PDF upload request."""

    filename: str
    outcome: str  # "uploaded" | "duplicate" | "rejected" | "failed"
    message: str
    paper_id: int | None = None
    duplicate_of_paper_id: int | None = None
    status: ProcessingStatus | None = None
    page_count: int | None = None
    section_count: int | None = None
    auto_analysis_completed: bool = False
    auto_compared_count: int = 0
    auto_compare_summary: str | None = None


class BatchUploadResponse(BaseModel):
    """Aggregate summary returned after processing a multi-PDF upload batch."""

    total_files: int
    uploaded_count: int
    duplicate_count: int
    rejected_count: int
    failed_count: int
    results: List[PaperUploadItemResult]


class PaperListResponse(BaseModel):
    """Paginated listing of papers belonging to the authenticated user."""

    total: int
    offset: int
    limit: int
    items: List[PaperSummaryResponse]


class DeletePaperResponse(BaseModel):
    """Confirmation returned after deleting a paper and its stored PDF."""

    deleted_paper_id: int
    filename: str
    file_removed: bool
