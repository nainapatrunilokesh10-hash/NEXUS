"""REST routes for Scientific Evidence Explorer, grounded Q&A, and opportunity discovery."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.enums import EpistemicType
from app.models.user import User
from app.schemas.evidence import (
    EvidenceAskRequest,
    EvidenceAskResponse,
    EvidenceListResponse,
    OpportunityDiscoveryResponse,
)
from app.services.evidence_service import ask_grounded_question, list_user_evidence
from app.services.opportunity_service import (
    discover_corpus_opportunities,
    list_user_opportunities,
)

router = APIRouter(tags=["Evidence Explorer & Opportunity Discovery"])


@router.get(
    "/evidence",
    response_model=EvidenceListResponse,
    summary="List and filter traceable evidence passages across uploaded papers",
)
def get_evidence(
    paper_id: int | None = Query(default=None),
    field_name: str | None = Query(default=None, max_length=100),
    epistemic_type: EpistemicType | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceListResponse:
    """Filter evidence records by paper, DNA field, epistemic tier, or keyword."""
    return list_user_evidence(
        db=db,
        user_id=current_user.id,
        paper_id=paper_id,
        field_name=field_name,
        epistemic_type=epistemic_type,
        search=search,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/evidence/ask",
    response_model=EvidenceAskResponse,
    summary="Ask an evidence-grounded question over uploaded papers",
)
def ask_evidence(
    payload: EvidenceAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceAskResponse:
    """Retrieve supporting passages and synthesize a cited answer (or abstain if absent)."""
    return ask_grounded_question(
        db=db,
        user_id=current_user.id,
        question=payload.question,
        top_k=payload.top_k,
    )


@router.post(
    "/opportunities/discover",
    response_model=OpportunityDiscoveryResponse,
    summary="Discover potentially underrepresented research areas in your collection",
)
def discover_opportunities(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OpportunityDiscoveryResponse:
    """Analyze corpus topics, methods, datasets, combinations, limitations, and future work."""
    return discover_corpus_opportunities(db, current_user.id)


@router.get(
    "/opportunities",
    response_model=OpportunityDiscoveryResponse,
    summary="Retrieve persisted corpus-scoped research opportunities",
)
def get_opportunities(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OpportunityDiscoveryResponse:
    """Return previously discovered opportunities with linked supporting papers and passages."""
    return list_user_opportunities(db, current_user.id)
