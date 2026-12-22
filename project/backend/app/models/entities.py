"""Normalized scientific entity tables and paper association tables."""

from typing import TYPE_CHECKING, List

from sqlalchemy import Column, ForeignKey, Integer, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.paper import ResearchPaper


paper_methodologies = Table(
    "paper_methodologies",
    Base.metadata,
    Column("paper_id", ForeignKey("research_papers.id", ondelete="CASCADE"), primary_key=True),
    Column("methodology_id", ForeignKey("methodologies.id", ondelete="CASCADE"), primary_key=True),
)

paper_datasets = Table(
    "paper_datasets",
    Base.metadata,
    Column("paper_id", ForeignKey("research_papers.id", ondelete="CASCADE"), primary_key=True),
    Column("dataset_id", ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
)

paper_algorithms = Table(
    "paper_algorithms",
    Base.metadata,
    Column("paper_id", ForeignKey("research_papers.id", ondelete="CASCADE"), primary_key=True),
    Column("algorithm_id", ForeignKey("algorithms.id", ondelete="CASCADE"), primary_key=True),
)

paper_topics = Table(
    "paper_topics",
    Base.metadata,
    Column("paper_id", ForeignKey("research_papers.id", ondelete="CASCADE"), primary_key=True),
    Column("topic_id", ForeignKey("research_topics.id", ondelete="CASCADE"), primary_key=True),
)


class Methodology(TimestampMixin, Base):
    """Canonical research methodology entity extracted across papers."""

    __tablename__ = "methodologies"
    __table_args__ = (UniqueConstraint("normalized_name", name="uq_methodologies_normalized_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    papers: Mapped[List["ResearchPaper"]] = relationship(
        secondary=paper_methodologies,
        back_populates="methodologies",
    )


class Dataset(TimestampMixin, Base):
    """Canonical dataset entity evaluated in uploaded research papers."""

    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("normalized_name", name="uq_datasets_normalized_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    domain: Mapped[str | None] = mapped_column(String(150), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    papers: Mapped[List["ResearchPaper"]] = relationship(
        secondary=paper_datasets,
        back_populates="datasets",
    )


class Algorithm(TimestampMixin, Base):
    """Canonical algorithm or model entity referenced in uploaded papers."""

    __tablename__ = "algorithms"
    __table_args__ = (UniqueConstraint("normalized_name", name="uq_algorithms_normalized_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    category: Mapped[str | None] = mapped_column(String(150), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    papers: Mapped[List["ResearchPaper"]] = relationship(
        secondary=paper_algorithms,
        back_populates="algorithms",
    )


class ResearchTopic(TimestampMixin, Base):
    """Canonical research topic/concept identified across uploaded papers."""

    __tablename__ = "research_topics"
    __table_args__ = (UniqueConstraint("normalized_name", name="uq_topics_normalized_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    papers: Mapped[List["ResearchPaper"]] = relationship(
        secondary=paper_topics,
        back_populates="topics",
    )
