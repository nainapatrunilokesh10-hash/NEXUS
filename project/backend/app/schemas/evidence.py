"""Pydantic v2 schemas for the Evidence Explorer, grounded Q&A, and opportunity discovery."""

from datetime import datetime
from typing import Any, Dict, List

from pydantic import BaseModel, Field

from app.models.enums import ConfidenceLevel, EpistemicType


class EvidenceRecordResponse(BaseModel):
    """Evidence passage enriched with its source paper title and section name."""

    id: int
    paper_id: int
    paper_title: str
    section_id: int | None
    section_name: str | None
    field_name: str
    claim: str
    passage: str
    page_number: int | None
    epistemic_type: EpistemicType
    confidence: ConfidenceLevel
    created_at: datetime


class EvidenceListResponse(BaseModel):
    """Paginated evidence explorer listing with epistemic-type breakdown counts."""

    total: int
    offset: int
    limit: int
    counts_by_epistemic_type: Dict[str, int]
    items: List[EvidenceRecordResponse]


class EvidenceAskRequest(BaseModel):
    """Request payload for evidence-grounded Q&A over uploaded papers."""

    question: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=12)


class EvidenceCitation(BaseModel):
    """Source passage citation backing a grounded Q&A response."""

    paper_id: int
    paper_title: str
    section_id: int
    section_name: str
    page_number: int | None
    snippet: str
    score: float


class EvidenceAskResponse(BaseModel):
    """Response from evidence-grounded Q&A (abstains cleanly if evidence is absent)."""

    question: str
    answer: str
    grounded: bool
    mode: str  # "llm_rag" | "extractive_fallback" | "abstained"
    citations: List[EvidenceCitation]
    epistemic_type: EpistemicType
    limitations_note: str


class SupportingPassagePreview(BaseModel):
    """Compact linked source passage embedded inside an opportunity card."""

    evidence_id: int
    paper_id: int
    paper_title: str
    field_name: str
    page_number: int | None
    passage: str


class OpportunityResponse(BaseModel):
    """Corpus-scoped potentially underrepresented research area."""

    id: int
    title: str
    category: str
    reason_for_identification: str
    supporting_paper_ids: List[int]
    supporting_paper_titles: List[str]
    supporting_evidence_ids: List[int]
    supporting_passages: List[SupportingPassagePreview]
    relevant_limitations: List[str]
    suggested_direction: str
    confidence: ConfidenceLevel
    analysis_limitations: str
    epistemic_type: EpistemicType
    extra_metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class OpportunityDiscoveryResponse(BaseModel):
    """Summary returned after discovering potentially underrepresented areas in a corpus."""

    papers_analyzed: int
    total_opportunities: int
    opportunities: List[OpportunityResponse]
    corpus_scope_warning: str
