"""Registry exporting all SQLAlchemy ORM models, association tables, and enums."""

from app.models.entities import (
    Algorithm,
    Dataset,
    Methodology,
    ResearchTopic,
    paper_algorithms,
    paper_datasets,
    paper_methodologies,
    paper_topics,
)
from app.models.enums import (
    ConfidenceLevel,
    EpistemicType,
    ExtractionMode,
    ProcessingStatus,
    RelationshipType,
)
from app.models.intelligence import (
    Evidence,
    PaperRelationship,
    ResearchOpportunity,
    ResearchSuggestion,
)
from app.models.paper import ExtractedSection, ResearchDNA, ResearchPaper
from app.models.user import User

__all__ = [
    "Algorithm",
    "ConfidenceLevel",
    "Dataset",
    "EpistemicType",
    "Evidence",
    "ExtractedSection",
    "ExtractionMode",
    "Methodology",
    "PaperRelationship",
    "ProcessingStatus",
    "RelationshipType",
    "ResearchDNA",
    "ResearchOpportunity",
    "ResearchPaper",
    "ResearchSuggestion",
    "ResearchTopic",
    "User",
    "paper_algorithms",
    "paper_datasets",
    "paper_methodologies",
    "paper_topics",
]
