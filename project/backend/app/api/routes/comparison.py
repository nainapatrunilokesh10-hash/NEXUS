"""REST routes for embeddings, similarity matrix, clustering, comparison, and search."""

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.exceptions import ValidationFailureError
from app.db.session import get_db
from app.models.user import User
from app.schemas.comparison import (
    CrossPaperComparisonResponse,
    EmbeddingRunResponse,
    SemanticSearchResponse,
    SimilarityMatrixResponse,
    TopicCluster,
)
from app.services.comparison_service import build_cross_paper_comparison
from app.services.embedding_service import (
    compute_and_store_embeddings,
    semantic_search_sections,
)

router = APIRouter(tags=["Embeddings & Cross-Paper Comparison"])


def _parse_paper_ids(paper_ids: str | None) -> List[int] | None:
    if not paper_ids or not paper_ids.strip():
        return None
    parsed: List[int] = []
    invalid: List[str] = []
    for chunk in paper_ids.split(","):
        token = chunk.strip()
        if not token:
            continue
        if token.isdigit() and int(token) > 0:
            parsed.append(int(token))
        else:
            invalid.append(token)
    if invalid:
        raise ValidationFailureError(
            "Query parameter 'paper_ids' must contain only positive integer IDs.",
            details={"invalid_tokens": invalid},
        )
    return parsed or None


@router.post(
    "/analysis/embeddings",
    response_model=EmbeddingRunResponse,
    summary="Compute semantic embeddings and rebuild paper similarity relationships",
)
def run_embeddings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmbeddingRunResponse:
    """Encode all user papers and persist similarity and shared-entity relationships."""
    run_info, _papers, _vectors, _sim, _vocab = compute_and_store_embeddings(db, current_user.id)
    return run_info


@router.get(
    "/analysis/compare",
    response_model=CrossPaperComparisonResponse,
    summary="Build complete cross-paper comparison matrix and analytics",
)
def compare_corpus(
    paper_ids: str | None = Query(default=None, description="Optional comma-separated paper IDs."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CrossPaperComparisonResponse:
    """Return comparison matrix, entity frequencies, repeated limitations, conflicts, and similarity."""
    return build_cross_paper_comparison(db, current_user.id, _parse_paper_ids(paper_ids))


@router.get(
    "/analysis/similarity",
    response_model=SimilarityMatrixResponse,
    summary="Retrieve pairwise similarity matrix and top related pairs",
)
def get_similarity(
    paper_ids: str | None = Query(default=None, description="Optional comma-separated paper IDs."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SimilarityMatrixResponse:
    """Return cosine similarity matrix and semantic clusters."""
    return build_cross_paper_comparison(db, current_user.id, _parse_paper_ids(paper_ids)).similarity_matrix


@router.get(
    "/analysis/clusters",
    response_model=List[TopicCluster],
    summary="Retrieve semantic topic clusters across uploaded papers",
)
def get_clusters(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[TopicCluster]:
    """Group papers into semantic topic clusters with representative terms."""
    return build_cross_paper_comparison(db, current_user.id).similarity_matrix.clusters


@router.get(
    "/search",
    response_model=SemanticSearchResponse,
    summary="Semantic search across extracted paper sections with page references",
)
def search_research(
    q: str = Query(..., min_length=2, max_length=300, description="Search query."),
    top_k: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SemanticSearchResponse:
    """Rank extracted passages by semantic similarity and keyword match."""
    backend, hits = semantic_search_sections(db, current_user.id, q, top_k=top_k)
    return SemanticSearchResponse(
        query=q,
        backend=backend,
        total_hits=len(hits),
        results=hits,
    )
