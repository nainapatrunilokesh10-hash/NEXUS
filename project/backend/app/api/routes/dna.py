"""REST routes for scientific extraction, Research DNA retrieval, and DNA comparison."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.enums import ExtractionMode
from app.models.paper import ResearchPaper
from app.models.user import User
from app.schemas.dna import (
    BatchAnalyzeResponse,
    DNACompareRequest,
    DNACompareResponse,
    PaperAnalysisResponse,
    ResearchDNAResponse,
)
from app.services.dna_service import (
    compare_paper_dna,
    get_paper_analysis,
    get_paper_dna,
)
from app.services.extraction_service import analyze_paper_science
from app.services.pdf_service import get_user_paper

router = APIRouter(tags=["Scientific Extraction & Research DNA"])


@router.post(
    "/papers/{paper_id}/analyze",
    response_model=PaperAnalysisResponse,
    summary="Run scientific extraction and generate Research DNA for a paper",
)
def analyze_single_paper(
    paper_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaperAnalysisResponse:
    """Extract scientific fields, normalize entities, build Research DNA, and map evidence."""
    paper = get_user_paper(db, current_user.id, paper_id)
    analyze_paper_science(db, paper)
    return get_paper_analysis(db, current_user.id, paper_id)


@router.post(
    "/papers/analyze-all",
    response_model=BatchAnalyzeResponse,
    summary="Run scientific extraction for all uploaded papers of the current user",
)
def analyze_all_papers(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BatchAnalyzeResponse:
    """Analyze every paper owned by the user that has extracted text sections."""
    stmt = (
        select(ResearchPaper)
        .where(ResearchPaper.user_id == current_user.id)
        .order_by(ResearchPaper.id.asc())
    )
    papers = list(db.execute(stmt).scalars().all())
    processed_ids: list[int] = []
    llm_count = 0
    heuristic_count = 0
    skipped_count = 0

    for paper in papers:
        if not paper.sections:
            skipped_count += 1
            continue
        updated = analyze_paper_science(db, paper)
        processed_ids.append(updated.id)
        if updated.extraction_mode == ExtractionMode.LLM:
            llm_count += 1
        else:
            heuristic_count += 1

    return BatchAnalyzeResponse(
        processed_count=len(processed_ids),
        llm_count=llm_count,
        heuristic_count=heuristic_count,
        skipped_count=skipped_count,
        paper_ids=processed_ids,
    )


@router.get(
    "/papers/{paper_id}/dna",
    response_model=ResearchDNAResponse,
    summary="Retrieve the structured Research DNA fingerprint for a paper",
)
def retrieve_paper_dna(
    paper_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResearchDNAResponse:
    """Return the persisted Research DNA fingerprint and normalized entities."""
    return get_paper_dna(db, current_user.id, paper_id)


@router.get(
    "/papers/{paper_id}/analysis",
    response_model=PaperAnalysisResponse,
    summary="Retrieve complete analysis (summary + DNA + evidence passages)",
)
def retrieve_paper_analysis(
    paper_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaperAnalysisResponse:
    """Return complete paper analysis, running extraction automatically if not yet built."""
    return get_paper_analysis(db, current_user.id, paper_id)


@router.post(
    "/dna/compare",
    response_model=DNACompareResponse,
    summary="Compare Research DNA fingerprints across 2 or more papers",
)
def compare_dna(
    payload: DNACompareRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DNACompareResponse:
    """Compute common, unique, and missing attributes across selected papers."""
    return compare_paper_dna(db, current_user.id, payload.paper_ids)
