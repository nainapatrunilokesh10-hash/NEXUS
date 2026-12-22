"""Shared domain enumerations used across ORM models and API schemas."""

from enum import Enum


class EpistemicType(str, Enum):
    """Distinguishes source-grounded facts from cross-paper patterns and AI hypotheses."""

    EXTRACTED_FACT = "extracted_fact"
    CROSS_PAPER_PATTERN = "cross_paper_pattern"
    AI_INTERPRETATION = "ai_interpretation"
    FUTURE_HYPOTHESIS = "future_hypothesis"


class ProcessingStatus(str, Enum):
    """Pipeline lifecycle states for an uploaded research paper."""

    QUEUED = "queued"
    VALIDATING = "validating"
    EXTRACTING_TEXT = "extracting_text"
    CLEANING = "cleaning"
    DETECTING_SECTIONS = "detecting_sections"
    EXTRACTING_SCIENCE = "extracting_science"
    BUILDING_DNA = "building_dna"
    EMBEDDING = "embedding"
    CROSS_ANALYZING = "cross_analyzing"
    MAPPING_EVIDENCE = "mapping_evidence"
    BUILDING_GRAPH = "building_graph"
    DISCOVERING_GAPS = "discovering_gaps"
    GENERATING_SUGGESTIONS = "generating_suggestions"
    COMPLETED = "completed"
    FAILED = "failed"


class RelationshipType(str, Enum):
    """Typed relationships connecting papers, concepts, and findings."""

    SIMILAR_TO = "similar_to"
    SHARES_METHOD = "shares_method"
    SHARES_DATASET = "shares_dataset"
    SHARES_ALGORITHM = "shares_algorithm"
    SHARES_TOPIC = "shares_topic"
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    EXTENDS = "extends"


class ConfidenceLevel(str, Enum):
    """Qualitative confidence tier for corpus-scoped insights."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ExtractionMode(str, Enum):
    """Indicates whether extraction used an external LLM or local deterministic heuristics."""

    LLM = "llm"
    HEURISTIC = "heuristic"
