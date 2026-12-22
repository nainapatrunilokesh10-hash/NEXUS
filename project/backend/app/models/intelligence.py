"""Evidence, PaperRelationship, ResearchOpportunity, and ResearchSuggestion ORM models."""

from typing import TYPE_CHECKING, Any, Dict, List

from sqlalchemy import (
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import ConfidenceLevel, EpistemicType, RelationshipType

if TYPE_CHECKING:
    from app.models.paper import ExtractedSection, ResearchPaper
    from app.models.user import User


class Evidence(TimestampMixin, Base):
    """Traceable source passage or synthesized statement linked to a paper and page."""

    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(
        ForeignKey("research_papers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    section_id: Mapped[int | None] = mapped_column(
        ForeignKey("extracted_sections.id", ondelete="SET NULL"),
        nullable=True,
    )

    field_name: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    passage: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    epistemic_type: Mapped[EpistemicType] = mapped_column(
        SAEnum(EpistemicType, name="evidence_epistemic_enum", native_enum=False),
        default=EpistemicType.EXTRACTED_FACT,
        index=True,
        nullable=False,
    )
    confidence: Mapped[ConfidenceLevel] = mapped_column(
        SAEnum(ConfidenceLevel, name="evidence_confidence_enum", native_enum=False),
        default=ConfidenceLevel.MEDIUM,
        nullable=False,
    )

    paper: Mapped["ResearchPaper"] = relationship(back_populates="evidence_items")
    section: Mapped["ExtractedSection | None"] = relationship(back_populates="evidence_items")


class PaperRelationship(TimestampMixin, Base):
    """Directed or symmetric relationship discovered between two uploaded papers."""

    __tablename__ = "paper_relationships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_paper_id: Mapped[int] = mapped_column(
        ForeignKey("research_papers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    target_paper_id: Mapped[int] = mapped_column(
        ForeignKey("research_papers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    relationship_type: Mapped[RelationshipType] = mapped_column(
        SAEnum(RelationshipType, name="relationship_type_enum", native_enum=False),
        index=True,
        nullable=False,
    )
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    shared_entities: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    epistemic_type: Mapped[EpistemicType] = mapped_column(
        SAEnum(EpistemicType, name="relationship_epistemic_enum", native_enum=False),
        default=EpistemicType.CROSS_PAPER_PATTERN,
        nullable=False,
    )
    evidence_ids: Mapped[List[int]] = mapped_column(JSON, default=list, nullable=False)

    source_paper: Mapped["ResearchPaper"] = relationship(
        foreign_keys=[source_paper_id],
        back_populates="outgoing_relationships",
    )
    target_paper: Mapped["ResearchPaper"] = relationship(
        foreign_keys=[target_paper_id],
        back_populates="incoming_relationships",
    )


class ResearchOpportunity(TimestampMixin, Base):
    """Potential underrepresented research area discovered inside the user's corpus."""

    __tablename__ = "research_opportunities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    reason_for_identification: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_paper_ids: Mapped[List[int]] = mapped_column(JSON, default=list, nullable=False)
    supporting_evidence_ids: Mapped[List[int]] = mapped_column(JSON, default=list, nullable=False)
    relevant_limitations: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    suggested_direction: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[ConfidenceLevel] = mapped_column(
        SAEnum(ConfidenceLevel, name="opportunity_confidence_enum", native_enum=False),
        default=ConfidenceLevel.LOW,
        nullable=False,
    )
    analysis_limitations: Mapped[str] = mapped_column(Text, nullable=False)
    epistemic_type: Mapped[EpistemicType] = mapped_column(
        SAEnum(EpistemicType, name="opportunity_epistemic_enum", native_enum=False),
        default=EpistemicType.CROSS_PAPER_PATTERN,
        nullable=False,
    )
    extra_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    owner: Mapped["User"] = relationship(back_populates="opportunities")


class ResearchSuggestion(TimestampMixin, Base):
    """AI-generated future research hypothesis grounded in corpus observations."""

    __tablename__ = "research_suggestions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    suggestion_type: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    research_question: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_methods: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    proposed_datasets: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    supporting_paper_ids: Mapped[List[int]] = mapped_column(JSON, default=list, nullable=False)
    supporting_evidence_ids: Mapped[List[int]] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[ConfidenceLevel] = mapped_column(
        SAEnum(ConfidenceLevel, name="suggestion_confidence_enum", native_enum=False),
        default=ConfidenceLevel.LOW,
        nullable=False,
    )
    requires_human_validation: Mapped[bool] = mapped_column(default=True, nullable=False)
    epistemic_type: Mapped[EpistemicType] = mapped_column(
        SAEnum(EpistemicType, name="suggestion_epistemic_enum", native_enum=False),
        default=EpistemicType.FUTURE_HYPOTHESIS,
        nullable=False,
    )

    owner: Mapped["User"] = relationship(back_populates="suggestions")
