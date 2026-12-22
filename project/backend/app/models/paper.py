"""ResearchPaper, ExtractedSection, and ResearchDNA ORM models."""

from typing import TYPE_CHECKING, List

from sqlalchemy import (
    Boolean,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.entities import (
    paper_algorithms,
    paper_datasets,
    paper_methodologies,
    paper_topics,
)
from app.models.enums import ExtractionMode, ProcessingStatus

if TYPE_CHECKING:
    from app.models.entities import Algorithm, Dataset, Methodology, ResearchTopic
    from app.models.intelligence import Evidence, PaperRelationship
    from app.models.user import User


class ResearchPaper(TimestampMixin, Base):
    """Uploaded research paper PDF metadata, processing state, and scientific links."""

    __tablename__ = "research_papers"
    __table_args__ = (
        UniqueConstraint("user_id", "sha256_hash", name="uq_user_paper_sha256"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_scanned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ocr_applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Bibliographic metadata extracted from the source PDF
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    authors: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    publication_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    abstract: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Processing lifecycle
    status: Mapped[ProcessingStatus] = mapped_column(
        SAEnum(ProcessingStatus, name="processing_status_enum", native_enum=False),
        default=ProcessingStatus.QUEUED,
        index=True,
        nullable=False,
    )
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_mode: Mapped[ExtractionMode | None] = mapped_column(
        SAEnum(ExtractionMode, name="extraction_mode_enum", native_enum=False),
        nullable=True,
    )
    embedding_json: Mapped[List[float] | None] = mapped_column(JSON, nullable=True)

    # Relationships
    owner: Mapped["User"] = relationship(back_populates="papers")
    sections: Mapped[List["ExtractedSection"]] = relationship(
        back_populates="paper",
        cascade="all, delete-orphan",
        order_by="ExtractedSection.sequence_index",
    )
    dna: Mapped["ResearchDNA | None"] = relationship(
        back_populates="paper",
        cascade="all, delete-orphan",
        uselist=False,
    )
    evidence_items: Mapped[List["Evidence"]] = relationship(
        back_populates="paper",
        cascade="all, delete-orphan",
    )
    outgoing_relationships: Mapped[List["PaperRelationship"]] = relationship(
        foreign_keys="PaperRelationship.source_paper_id",
        back_populates="source_paper",
        cascade="all, delete-orphan",
    )
    incoming_relationships: Mapped[List["PaperRelationship"]] = relationship(
        foreign_keys="PaperRelationship.target_paper_id",
        back_populates="target_paper",
        cascade="all, delete-orphan",
    )

    methodologies: Mapped[List["Methodology"]] = relationship(
        secondary=paper_methodologies,
        back_populates="papers",
    )
    datasets: Mapped[List["Dataset"]] = relationship(
        secondary=paper_datasets,
        back_populates="papers",
    )
    algorithms: Mapped[List["Algorithm"]] = relationship(
        secondary=paper_algorithms,
        back_populates="papers",
    )
    topics: Mapped[List["ResearchTopic"]] = relationship(
        secondary=paper_topics,
        back_populates="papers",
    )


class ExtractedSection(TimestampMixin, Base):
    """Cleaned text section/chunk extracted from a specific page range of a paper."""

    __tablename__ = "extracted_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(
        ForeignKey("research_papers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    section_name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    page_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sequence_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    paper: Mapped["ResearchPaper"] = relationship(back_populates="sections")
    evidence_items: Mapped[List["Evidence"]] = relationship(back_populates="section")


class ResearchDNA(TimestampMixin, Base):
    """Structured scientific fingerprint representing a single research paper."""

    __tablename__ = "research_dna"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(
        ForeignKey("research_papers.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    research_problem: Mapped[str | None] = mapped_column(Text, nullable=True)
    research_objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    methodology: Mapped[str | None] = mapped_column(Text, nullable=True)
    algorithms: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    datasets: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    experimental_setup: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluation_metrics: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    results_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    key_findings: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    limitations: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    future_directions: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    missing_fields: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)

    extraction_mode: Mapped[ExtractionMode] = mapped_column(
        SAEnum(ExtractionMode, name="dna_extraction_mode_enum", native_enum=False),
        default=ExtractionMode.HEURISTIC,
        nullable=False,
    )

    paper: Mapped["ResearchPaper"] = relationship(back_populates="dna")
