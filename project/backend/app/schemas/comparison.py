"""Pydantic v2 schemas for embeddings, similarity, clustering, search, and comparison."""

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
    research_objective: str | None = None
    key_findings: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)


class RepeatedLimitationItem(BaseModel):
    """Limitation theme appearing across multiple papers in the uploaded corpus."""

    theme: str
    count: int
    paper_ids: List[int]
    sample_statements: List[str]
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
    similarity_matrix: SimilarityMatrixResponse
    epistemic_note: str
