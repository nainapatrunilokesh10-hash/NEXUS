"""Pydantic v2 schemas for the Knowledge Graph and Research Suggestions APIs."""

from datetime import datetime
from typing import Any, Dict, List

from pydantic import BaseModel, Field

from app.models.enums import ConfidenceLevel, EpistemicType
from app.schemas.evidence import SupportingPassagePreview


class GraphNode(BaseModel):
    """Node representing a research paper or normalized scientific concept."""

    id: str
    label: str
    node_type: str  # "paper" | "methodology" | "dataset" | "algorithm" | "topic"
    entity_id: int | None = None
    degree: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    """Edge linking two papers or a paper to an extracted scientific entity."""

    id: str
    source: str
    target: str
    relationship_type: str
    weight: float = 1.0
    rationale: str = ""
    epistemic_type: EpistemicType = EpistemicType.EXTRACTED_FACT
    shared_entities: List[str] = Field(default_factory=list)


class GraphStats(BaseModel):
    """Summary topology metrics for the user's knowledge graph."""

    total_nodes: int
    total_edges: int
    paper_count: int
    entity_count: int
    connected_components: int
    density: float
    backend: str


class KnowledgeGraphResponse(BaseModel):
    """Full interactive knowledge graph payload for a user's paper corpus."""

    nodes: List[GraphNode]
    edges: List[GraphEdge]
    stats: GraphStats
    epistemic_note: str


class GraphNeighborhoodResponse(BaseModel):
    """Ego-graph neighborhood centered on a single node."""

    center_node: GraphNode
    neighbors: List[GraphNode]
    edges: List[GraphEdge]


class SuggestionResponse(BaseModel):
    """Corpus-grounded future research hypothesis requiring human validation."""

    id: int
    title: str
    suggestion_type: str
    research_question: str
    rationale: str
    proposed_methods: List[str] = Field(default_factory=list)
    proposed_datasets: List[str] = Field(default_factory=list)
    supporting_paper_ids: List[int] = Field(default_factory=list)
    supporting_paper_titles: List[str] = Field(default_factory=list)
    supporting_evidence_ids: List[int] = Field(default_factory=list)
    supporting_passages: List[SupportingPassagePreview] = Field(default_factory=list)
    confidence: ConfidenceLevel
    requires_human_validation: bool = True
    epistemic_type: EpistemicType = EpistemicType.FUTURE_HYPOTHESIS
    created_at: datetime


class SuggestionListResponse(BaseModel):
    """Envelope listing persisted research suggestions for the current user."""

    papers_analyzed: int
    total_suggestions: int
    suggestions: List[SuggestionResponse]
    epistemic_warning: str
