"""Multi-PDF upload, paper library CRUD, status polling, and reprocessing routes."""

import logging
from typing import List

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.exceptions import ValidationFailureError
from app.db.session import get_db
from app.models.enums import ProcessingStatus
from app.models.user import User
from app.schemas.paper import (
    BatchUploadResponse,
    DeletePaperResponse,
    PaperDetailResponse,
    PaperListResponse,
    PaperStatusResponse,
    PaperSummaryResponse,
    PaperUploadItemResult,
)
from app.services.external_research_service import auto_compare_with_existing
from app.services.extraction_service import analyze_paper_science
from app.services.pdf_service import (
    delete_user_paper,
    get_user_paper,
    ingest_single_upload,
    list_user_papers,
    process_paper_ingestion,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/papers", tags=["Research Papers"])


@router.post(
    "/upload",
    response_model=BatchUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and process one or more research-paper PDFs",
)
async def upload_papers(
    files: List[UploadFile] = File(..., description="One or more PDF research papers."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BatchUploadResponse:
    """Validate, deduplicate, extract text/sections, and persist each uploaded PDF."""
    settings = get_settings()
    if not files:
        raise ValidationFailureError("At least one PDF file must be provided.")
    if len(files) > settings.MAX_FILES_PER_BATCH:
        raise ValidationFailureError(
            f"Upload batch exceeds maximum of {settings.MAX_FILES_PER_BATCH} files.",
            details={"max_files": settings.MAX_FILES_PER_BATCH, "received": len(files)},
        )

    results: List[PaperUploadItemResult] = []
    uploaded_count = 0
    duplicate_count = 0
    rejected_count = 0
    failed_count = 0

    for upload in files:
        content = await upload.read(settings.max_upload_bytes + 1)
        await upload.close()

        outcome, message, paper, dup_id = ingest_single_upload(
            db=db,
            user_id=current_user.id,
            raw_filename=upload.filename,
            content=content,
        )
        auto_analysis_completed = False
        auto_compared_count = 0
        auto_compare_summary: str | None = None

        if outcome == "uploaded":
            uploaded_count += 1
            if paper is not None and settings.AUTO_COMPARE_ON_UPLOAD and paper.sections:
                try:
                    paper = analyze_paper_science(db, paper)
                    auto_analysis_completed = True
                    cmp_result = auto_compare_with_existing(db, current_user.id, paper.id)
                    auto_compared_count = cmp_result.existing_papers_count
                    auto_compare_summary = cmp_result.overall_summary
                except Exception as exc:
                    logger.warning("Auto-compare after upload failed for paper_id=%s: %s", paper.id, exc)
        elif outcome == "duplicate":
            duplicate_count += 1
        elif outcome == "rejected":
            rejected_count += 1
        else:
            failed_count += 1

        results.append(
            PaperUploadItemResult(
                filename=upload.filename or "untitled.pdf",
                outcome=outcome,
                message=message,
                paper_id=paper.id if paper is not None and outcome != "duplicate" else None,
                duplicate_of_paper_id=dup_id,
                status=paper.status if paper is not None else None,
                page_count=paper.page_count if paper is not None else None,
                section_count=len(paper.sections) if paper is not None and outcome == "uploaded" else None,
                auto_analysis_completed=auto_analysis_completed,
                auto_compared_count=auto_compared_count,
                auto_compare_summary=auto_compare_summary,
            )
        )

    return BatchUploadResponse(
        total_files=len(files),
        uploaded_count=uploaded_count,
        duplicate_count=duplicate_count,
        rejected_count=rejected_count,
        failed_count=failed_count,
        results=results,
    )


@router.get(
    "",
    response_model=PaperListResponse,
    summary="List uploaded papers for the authenticated user",
)
def list_papers(
    search: str | None = Query(default=None, max_length=200),
    paper_status: ProcessingStatus | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaperListResponse:
    """Return paginated paper metadata with optional search and status filters."""
    total, items = list_user_papers(
        db=db,
        user_id=current_user.id,
        search=search,
        status=paper_status,
        offset=offset,
        limit=limit,
    )
    return PaperListResponse(
        total=total,
        offset=offset,
        limit=limit,
        items=[PaperSummaryResponse.model_validate(item) for item in items],
    )


@router.get(
    "/{paper_id}",
    response_model=PaperDetailResponse,
    summary="Retrieve a paper and all extracted sections",
)
def get_paper(
    paper_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaperDetailResponse:
    """Return complete metadata and page-referenced extracted sections for one paper."""
    paper = get_user_paper(db, current_user.id, paper_id)
    return PaperDetailResponse.model_validate(paper)


@router.get(
    "/{paper_id}/status",
    response_model=PaperStatusResponse,
    summary="Poll processing status for an uploaded paper",
)
def get_paper_status(
    paper_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaperStatusResponse:
    """Return lightweight lifecycle status and progress percentage for one paper."""
    paper = get_user_paper(db, current_user.id, paper_id)
    return PaperStatusResponse.model_validate(paper)


@router.post(
    "/{paper_id}/reprocess",
    response_model=PaperDetailResponse,
    summary="Re-run text extraction and section identification for a paper",
)
def reprocess_paper(
    paper_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaperDetailResponse:
    """Re-execute PDF extraction on an already-uploaded paper."""
    paper = get_user_paper(db, current_user.id, paper_id)
    updated = process_paper_ingestion(db, paper)
    return PaperDetailResponse.model_validate(updated)


@router.delete(
    "/{paper_id}",
    response_model=DeletePaperResponse,
    summary="Delete a paper and its stored PDF file",
)
def delete_paper(
    paper_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DeletePaperResponse:
    """Delete a paper, cascade its extracted sections/evidence, and remove the stored PDF."""
    filename, file_removed = delete_user_paper(db, current_user.id, paper_id)
    return DeletePaperResponse(
        deleted_paper_id=paper_id,
        filename=filename,
        file_removed=file_removed,
    )
