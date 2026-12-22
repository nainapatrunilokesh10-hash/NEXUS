"""Phase 1 verification tests: config, database schema, security, and health API."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AuthenticationError
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.base import Base
from app.db.session import create_db_engine, init_db
from app.main import app
from app.models import (
    Algorithm,
    ConfidenceLevel,
    Dataset,
    EpistemicType,
    Evidence,
    ExtractedSection,
    ExtractionMode,
    Methodology,
    PaperRelationship,
    ProcessingStatus,
    RelationshipType,
    ResearchDNA,
    ResearchOpportunity,
    ResearchPaper,
    ResearchSuggestion,
    ResearchTopic,
    User,
)
from sqlalchemy.orm import sessionmaker

EXPECTED_TABLES = {
    "users",
    "research_papers",
    "extracted_sections",
    "research_dna",
    "methodologies",
    "datasets",
    "algorithms",
    "research_topics",
    "evidence",
    "paper_relationships",
    "research_opportunities",
    "research_suggestions",
    "paper_methodologies",
    "paper_datasets",
    "paper_algorithms",
    "paper_topics",
}


def test_database_tables_and_foreign_keys(tmp_path: Path) -> None:
    """All 12 core tables + 4 join tables initialize cleanly and enforce foreign keys."""
    db_file = tmp_path / "test_nexus.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=test_engine)

    inspector = inspect(test_engine)
    created_tables = set(inspector.get_table_names())
    assert EXPECTED_TABLES.issubset(created_tables)

    Session = sessionmaker(bind=test_engine, future=True)
    with Session() as session:
        # Foreign-key enforcement check: invalid user_id must fail
        orphan_paper = ResearchPaper(
            user_id=99999,
            original_filename="orphan.pdf",
            storage_key="orphan-uuid.pdf",
            sha256_hash="0" * 64,
            file_size_bytes=1234,
        )
        session.add(orphan_paper)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Valid full relationship roundtrip across all core tables
        user = User(
            email="researcher@example.edu",
            full_name="Ada Lovelace",
            password_hash=hash_password("strong-pass-123"),
            institution="Analytical Engine Lab",
        )
        session.add(user)
        session.flush()

        paper_a = ResearchPaper(
            user_id=user.id,
            original_filename="paper_a.pdf",
            storage_key="uuid-a.pdf",
            sha256_hash="a" * 64,
            file_size_bytes=4096,
            page_count=5,
            status=ProcessingStatus.COMPLETED,
            extraction_mode=ExtractionMode.HEURISTIC,
            title="Study A",
            authors=["Author One"],
        )
        paper_b = ResearchPaper(
            user_id=user.id,
            original_filename="paper_b.pdf",
            storage_key="uuid-b.pdf",
            sha256_hash="b" * 64,
            file_size_bytes=5120,
            page_count=6,
            status=ProcessingStatus.COMPLETED,
            extraction_mode=ExtractionMode.HEURISTIC,
            title="Study B",
            authors=["Author Two"],
        )
        method = Methodology(name="Controlled Experiment", normalized_name="controlled experiment")
        dataset = Dataset(name="ImageNet", normalized_name="imagenet")
        algo = Algorithm(name="Transformer", normalized_name="transformer")
        topic = ResearchTopic(name="Computer Vision", normalized_name="computer vision")

        paper_a.methodologies.append(method)
        paper_a.datasets.append(dataset)
        paper_a.algorithms.append(algo)
        paper_a.topics.append(topic)

        session.add_all([paper_a, paper_b])
        session.flush()

        section = ExtractedSection(
            paper_id=paper_a.id,
            section_name="abstract",
            content="Sample abstract text.",
            page_start=1,
            page_end=1,
            sequence_index=0,
            char_count=21,
        )
        dna = ResearchDNA(
            paper_id=paper_a.id,
            research_problem="Scaling vision models",
            algorithms=["Transformer"],
            datasets=["ImageNet"],
        )
        session.add_all([section, dna])
        session.flush()

        evidence = Evidence(
            paper_id=paper_a.id,
            section_id=section.id,
            field_name="abstract",
            claim="Evaluated on ImageNet",
            passage="Sample abstract text.",
            page_number=1,
            epistemic_type=EpistemicType.EXTRACTED_FACT,
            confidence=ConfidenceLevel.HIGH,
        )
        rel = PaperRelationship(
            source_paper_id=paper_a.id,
            target_paper_id=paper_b.id,
            relationship_type=RelationshipType.SIMILAR_TO,
            score=0.72,
            rationale="Shared domain keywords.",
            epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
        )
        opp = ResearchOpportunity(
            user_id=user.id,
            title="Limited dataset diversity in corpus",
            category="dataset_diversity",
            reason_for_identification="Only 1 dataset represented across uploaded papers.",
            supporting_paper_ids=[paper_a.id],
            supporting_evidence_ids=[],
            relevant_limitations=[],
            suggested_direction="Evaluate on additional out-of-distribution datasets.",
            confidence=ConfidenceLevel.LOW,
            analysis_limitations="Based solely on 2 uploaded test papers.",
        )
        suggestion = ResearchSuggestion(
            user_id=user.id,
            title="Cross-dataset generalization study",
            suggestion_type="dataset_combination",
            research_question="Does the approach generalize beyond ImageNet?",
            rationale="Only ImageNet appears in the test corpus.",
            proposed_methods=["Controlled Experiment"],
            proposed_datasets=["ImageNet"],
            supporting_paper_ids=[paper_a.id],
            supporting_evidence_ids=[],
            confidence=ConfidenceLevel.LOW,
        )
        session.add_all([evidence, rel, opp, suggestion])
        session.commit()

        assert session.execute(text("SELECT COUNT(*) FROM research_papers")).scalar_one() == 2
        assert len(paper_a.methodologies) == 1
        assert paper_a.dna is not None

    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def test_password_hashing_and_jwt_roundtrip() -> None:
    """Bcrypt password hashing and JWT encode/decode behave securely."""
    secret = "nexus-test-password-2026"
    hashed = hash_password(secret)
    assert hashed != secret
    assert verify_password(secret, hashed) is True
    assert verify_password("wrong-password", hashed) is False

    token = create_access_token(subject="42", extra_claims={"role": "researcher"})
    decoded = decode_access_token(token)
    assert decoded["sub"] == "42"
    assert decoded["role"] == "researcher"

    with pytest.raises(AuthenticationError):
        decode_access_token("not-a-valid-token")


def test_health_and_openapi_endpoints() -> None:
    """FastAPI app boots via lifespan, serves /health, root, and OpenAPI schema."""
    with TestClient(app) as client:
        root_res = client.get("/")
        assert root_res.status_code == 200
        assert root_res.json()["docs"] == "/docs"

        health_res = client.get("/api/v1/health")
        assert health_res.status_code == 200
        payload = health_res.json()
        assert payload["status"] == "ok"
        assert payload["database_connected"] is True
        assert payload["database_dialect"] == "sqlite"
        assert "capabilities" in payload
        assert "llm_configured" in payload["capabilities"]

        openapi_res = client.get("/api/v1/openapi.json")
        assert openapi_res.status_code == 200
        assert "/api/v1/health" in openapi_res.json()["paths"]
