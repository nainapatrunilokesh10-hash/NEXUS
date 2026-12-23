"""Pydantic v2 schemas for scientific extraction, Research DNA, and DNA comparison."""

from datetime import datetime
from typing import Dict, List

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ConfidenceLevel, EpistemicType, ExtractionMode
from app.schemas.paper import PaperSummaryResponse


class ExtractedSciencePayload(BaseModel):
    """Strict schema shared by LLM extraction and deterministic heuristic extraction."""

    research_problem: str | None = None
    research_objective: str | None = None
    methodology: str | None = None
    methodologies: List[str] = Field(default_factory=list)
    algorithms: List[str] = Field(default_factory=list)
    datasets: List[str] = Field(default_factory=list)
    experimental_setup: str | None = None
    evaluation_metrics: List[str] = Field(default_factory=list)
    results_summary: str | None = None
    key_findings: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    future_directions: List[str] = Field(default_factory=list)
    topics: List[str] = Field(default_factory=list)


class EntityItemResponse(BaseModel):
    """Canonical entity record linked to a paper (method, dataset, algorithm, topic)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    normalized_name: str


class EvidenceItemResponse(BaseModel):
    """Traceable source passage supporting an extracted scientific field."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    paper_id: int
    section_id: int | None
    field_name: str
    claim: str
    passage: str
    page_number: int | None
    epistemic_type: EpistemicType
    confidence: ConfidenceLevel


class ResearchDNAResponse(BaseModel):
    """Structured scientific fingerprint representing a single paper."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    paper_id: int
    research_problem: str | None
    research_objective: str | None
    methodology: str | None
    algorithms: List[str] = Field(default_factory=list)
    datasets: List[str] = Field(default_factory=list)
    experimental_setup: str | None
    evaluation_metrics: List[str] = Field(default_factory=list)
    results_summary: str | None
    key_findings: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    future_directions: List[str] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)
    extraction_mode: ExtractionMode
    methodologies: List[EntityItemResponse] = Field(default_factory=list)
    dataset_entities: List[EntityItemResponse] = Field(default_factory=list)
    algorithm_entities: List[EntityItemResponse] = Field(default_factory=list)
    topics: List[EntityItemResponse] = Field(default_factory=list)
    evidence_count: int = 0
    updated_at: datetime


class PaperAnalysisResponse(BaseModel):
    """Complete single-paper analysis view combining metadata, DNA, and evidence."""

    paper: PaperSummaryResponse
    dna: ResearchDNAResponse
    evidence: List[EvidenceItemResponse]


class BatchAnalyzeResponse(BaseModel):
    """Summary returned when running scientific extraction on all user papers."""

    processed_count: int
    llm_count: int
    heuristic_count: int
    skipped_count: int
    paper_ids: List[int]


class DNACompareRequest(BaseModel):
    """Request payload specifying 2 to 20 papers for side-by-side DNA comparison."""

    paper_ids: List[int] = Field(min_length=2, max_length=20)


class DNACompareFieldDiff(BaseModel):
    """Comparison breakdown for one Research DNA dimension across multiple papers."""

    field_name: str
    field_type: str  # "list" | "text"
    meaning: str = ""
    values_by_paper: Dict[str, List[str] | str | None]
    common_items: List[str] = Field(default_factory=list)
    partial_overlaps: Dict[str, List[int]] = Field(default_factory=dict)
    unique_by_paper: Dict[str, List[str]] = Field(default_factory=dict)
    coverage_count: int
    missing_paper_ids: List[int] = Field(default_factory=list)


class DNACompareResponse(BaseModel):
    """Structured multi-paper Research DNA diff response."""

    papers: List[PaperSummaryResponse]
    shared_algorithms: List[str]
    shared_datasets: List[str]
    shared_metrics: List[str]
    shared_methodologies: List[str]
    shared_topics: List[str]
    field_diffs: List[DNACompareFieldDiff]
    omitted_empty_fields: List[str] = Field(default_factory=list)
    completeness_by_paper: Dict[str, float] = Field(default_factory=dict)
    completeness_formula: str = "Covered canonical aspects out of 12 × 100."
    epistemic_type: EpistemicType = EpistemicType.CROSS_PAPER_PATTERN
    note: str
