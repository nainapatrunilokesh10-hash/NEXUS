"""Pydantic v2 schemas for embeddings, similarity, clustering, search, and comparison."""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field

from app.models.enums import ConfidenceLevel, EpistemicType, ExtractionMode, RelationshipType


class EmbeddingRunResponse(BaseModel):
    """Summary returned after computing semantic embeddings and paper relationships."""

    backend: str
    papers_embedded: int
    relationships_created: int
    vector_dimension: int
    paper_ids: List[int]


class PaperSimilarityPair(BaseModel):
    """Pairwise similarity and shared scientific concepts between two papers."""

    source_paper_id: int
    target_paper_id: int
    source_title: str
    target_title: str
    similarity_score: float
    shared_entities: List[str] = Field(default_factory=list)
    relationship_type: RelationshipType


class TopicCluster(BaseModel):
    """Semantic grouping of related papers with representative top terms."""

    cluster_id: int
    label: str
    top_terms: List[str] = Field(default_factory=list)
    paper_ids: List[int] = Field(default_factory=list)
    paper_titles: List[str] = Field(default_factory=list)


class SimilarityMatrixResponse(BaseModel):
    """Pairwise cosine similarity matrix across analyzed papers."""

    paper_ids: List[int]
    paper_titles: List[str]
    matrix: List[List[float]]
    top_pairs: List[PaperSimilarityPair]
    clusters: List[TopicCluster]
    embedding_backend: str
    epistemic_type: EpistemicType = EpistemicType.CROSS_PAPER_PATTERN


class EntityFrequencyItem(BaseModel):
    """Frequency count of a methodology, dataset, algorithm, metric, or topic."""

    name: str
    count: int
    percentage: float
    paper_ids: List[int] = Field(default_factory=list)


class ComparisonMatrixRow(BaseModel):
    """Structured row representing one paper inside the cross-paper comparison matrix."""

    paper_id: int
    title: str
    publication_year: int | None
    extraction_mode: ExtractionMode | None
    methodologies: List[str] = Field(default_factory=list)
    algorithms: List[str] = Field(default_factory=list)
    datasets: List[str] = Field(default_factory=list)
    evaluation_metrics: List[str] = Field(default_factory=list)
    topics: List[str] = Field(default_factory=list)
    research_problem: str | None = None
    research_objective: str | None = None
    methodology: str | None = None
    experimental_setup: str | None = None
    results_summary: str | None = None
    key_findings: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    future_directions: List[str] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)
    completeness_score: float = 0.0


class AspectCoverageItem(BaseModel):
    """Tracks how completely a single research aspect is extracted across the corpus."""

    aspect: str
    label: str
    covered_count: int
    total_papers: int
    coverage_pct: float
    meaning: str = ""
    missing_paper_ids: List[int] = Field(default_factory=list)


class IntegrationStatusResponse(BaseModel):
    """Non-secret configuration status for automatic comparison & external research APIs."""

    gemini_configured: bool
    gemini_model: str
    scispace_configured: bool
    external_fallback_enabled: bool
    auto_compare_on_upload: bool
    max_recent_window_days: int


class ExternalPaperCandidate(BaseModel):
    """Recent external research paper fetched from SciSpace or fallback scholarly APIs."""

    paper_id: str
    title: str
    authors: List[str] = Field(default_factory=list)
    published_date: str
    days_old: int
    source: str  # "scispace" | "openalex" | "arxiv"
    abstract: str | None = None
    url: str | None = None
    venue: str | None = None
    methodologies: List[str] = Field(default_factory=list)
    algorithms: List[str] = Field(default_factory=list)
    datasets: List[str] = Field(default_factory=list)
    evaluation_metrics: List[str] = Field(default_factory=list)
    key_findings: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    relevance_score: float = 0.0


class AspectComparisonRow(BaseModel):
    """Side-by-side comparison row for one valid, non-null research aspect."""

    aspect: str
    label: str
    meaning: str = ""
    target_value: str
    compared_summary: str
    overlap_notes: str
    gap_or_delta: str
    reason: str = ""
    overlap_pct: float | None = None
    overlap_formula: str = ""


class AutoCompareResponse(BaseModel):
    """Automatic comprehensive comparison of one uploaded paper vs existing corpus papers."""

    target_paper_id: int
    target_paper_title: str
    existing_papers_count: int
    synthesis_mode: str  # "gemini" | "heuristic"
    overall_summary: str
    valid_aspects_compared: int = 0
    omitted_null_aspects: List[str] = Field(default_factory=list)
    overall_overlap_pct: float | None = None
    overall_overlap_formula: str = ""
    similarity_highlights: List[PaperSimilarityPair] = Field(default_factory=list)
    aspect_comparisons: List[AspectComparisonRow] = Field(default_factory=list)
    shared_strengths: List[str] = Field(default_factory=list)
    key_differences: List[str] = Field(default_factory=list)
    missing_aspects_in_target: List[str] = Field(default_factory=list)
    conflict_candidates: List[ConflictCandidate] = Field(default_factory=list)
    epistemic_type: EpistemicType = EpistemicType.AI_INTERPRETATION
    notes: str


class LatestPapersCompareResponse(BaseModel):
    """Comparison of an uploaded paper against recent papers published within at most 2 months."""

    target_paper_id: int
    target_paper_title: str
    search_query: str
    window_start: str
    window_end: str
    max_days: int
    discovery_source: str  # "scispace" | "openalex" | "arxiv" | "none"
    synthesis_mode: str  # "gemini" | "heuristic"
    latest_papers_found: int
    valid_aspects_compared: int = 0
    omitted_null_aspects: List[str] = Field(default_factory=list)
    overall_overlap_pct: float | None = None
    overall_overlap_formula: str = ""
    latest_papers: List[ExternalPaperCandidate] = Field(default_factory=list)
    overall_summary: str
    aspect_comparisons: List[AspectComparisonRow] = Field(default_factory=list)
    novelty_assessment: str
    advancements_in_latest: List[str] = Field(default_factory=list)
    recommended_followups: List[str] = Field(default_factory=list)
    missing_aspects_in_target: List[str] = Field(default_factory=list)
    epistemic_type: EpistemicType = EpistemicType.AI_INTERPRETATION
    notes: str


class RepeatedLimitationItem(BaseModel):
    """Limitation theme appearing across multiple papers in the uploaded corpus."""

    theme: str
    count: int
    paper_ids: List[int]
    sample_statements: List[str]
    meaning: str = "Highlights a limitation keyword appearing in 2 or more distinct uploaded papers."
    epistemic_type: EpistemicType = EpistemicType.CROSS_PAPER_PATTERN


class ConflictCandidate(BaseModel):
    """Potential conflicting or divergent finding requiring human verification."""

    shared_context: str
    paper_a_id: int
    paper_a_title: str
    paper_a_claim: str
    paper_b_id: int
    paper_b_title: str
    paper_b_claim: str
    rationale: str
    meaning: str = "Flags opposing performance phrasing over a shared algorithm or dataset; verify experimental conditions before treating as a contradiction."
    confidence: ConfidenceLevel
    epistemic_type: EpistemicType = EpistemicType.AI_INTERPRETATION


class SemanticSearchResult(BaseModel):
    """Single passage hit from semantic search across uploaded papers."""

    paper_id: int
    paper_title: str
    section_id: int
    section_name: str
    page_number: int | None
    snippet: str
    score: float
    epistemic_type: EpistemicType = EpistemicType.EXTRACTED_FACT


class SemanticSearchResponse(BaseModel):
    """Response envelope for semantic content search."""

    query: str
    backend: str
    total_hits: int
    results: List[SemanticSearchResult]


class CrossPaperComparisonResponse(BaseModel):
    """Aggregate payload powering the Cross-Paper Comparison Studio."""

    papers_analyzed: int
    embedding_backend: str
    matrix_rows: List[ComparisonMatrixRow]
    methodology_frequency: List[EntityFrequencyItem]
    dataset_frequency: List[EntityFrequencyItem]
    algorithm_frequency: List[EntityFrequencyItem]
    metric_frequency: List[EntityFrequencyItem]
    topic_frequency: List[EntityFrequencyItem]
    repeated_limitations: List[RepeatedLimitationItem]
    conflict_candidates: List[ConflictCandidate]
    aspect_coverage: List[AspectCoverageItem] = Field(default_factory=list)
    similarity_matrix: SimilarityMatrixResponse
    epistemic_note: str
