"""User ORM model for authentication and ownership isolation."""

from typing import TYPE_CHECKING, List

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.intelligence import ResearchOpportunity, ResearchSuggestion
    from app.models.paper import ResearchPaper


class User(TimestampMixin, Base):
    """Registered researcher account."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    institution: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    papers: Mapped[List["ResearchPaper"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    opportunities: Mapped[List["ResearchOpportunity"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    suggestions: Mapped[List["ResearchSuggestion"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )
