"""REST routes for the Knowledge Graph and Research Suggestions APIs."""

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.graph import (
    GraphNeighborhoodResponse,
    KnowledgeGraphResponse,
    SuggestionListResponse,
)
from app.services.graph_service import (
    get_graph_node_neighborhood,
    get_knowledge_graph,
    rebuild_knowledge_graph,
)
from app.services.suggestions_service import (
    generate_research_suggestions,
    list_user_suggestions,
)

router = APIRouter(tags=["Knowledge Graph & Research Suggestions"])


def _parse_csv(raw: str | None) -> List[str] | None:
    if not raw or not raw.strip():
        return None
    items = [tok.strip() for tok in raw.split(",") if tok.strip()]
    return items or None


@router.get(
    "/graph",
    response_model=KnowledgeGraphResponse,
    summary="Retrieve the interactive knowledge graph for your paper collection",
)
def retrieve_graph(
    include_entities: bool = Query(default=True),
    relationship_types: str | None = Query(
        default=None,
        description="Optional comma-separated relationship types to include.",
    ),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> KnowledgeGraphResponse:
    """Return read-only paper and entity nodes, typed edges, and topology metrics."""
    return get_knowledge_graph(
        db=db,
        user_id=current_user.id,
        include_entities=include_entities,
        relationship_types=_parse_csv(relationship_types),
    )


@router.post(
    "/graph/rebuild",
    response_model=KnowledgeGraphResponse,
    summary="Rebuild DNA, embeddings, relationships, and return the knowledge graph",
)
def rebuild_graph(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> KnowledgeGraphResponse:
    """Recompute missing DNA, refresh semantic relationships, and return updated graph."""
    return rebuild_knowledge_graph(db, current_user.id)


@router.get(
    "/graph/nodes/{node_id:path}",
    response_model=GraphNeighborhoodResponse,
    summary="Inspect a single graph node and its immediate neighbors",
)
def retrieve_node_neighborhood(
    node_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GraphNeighborhoodResponse:
    """Return ego-network neighborhood for a paper or entity node (e.g., paper:1)."""
    return get_graph_node_neighborhood(db, current_user.id, node_id)


@router.post(
    "/suggestions/generate",
    response_model=SuggestionListResponse,
    summary="Generate corpus-grounded future research hypotheses",
)
def generate_suggestions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SuggestionListResponse:
    """Synthesize testable research hypotheses from opportunities and evidence."""
    return generate_research_suggestions(db, current_user.id)


@router.get(
    "/suggestions",
    response_model=SuggestionListResponse,
    summary="Retrieve persisted future research suggestions",
)
def retrieve_suggestions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SuggestionListResponse:
    """Return previously generated hypotheses with supporting papers and passages."""
    return list_user_suggestions(db, current_user.id)
