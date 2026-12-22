"""Phase 6 tests: Knowledge Graph construction, neighborhood queries, and Research Suggestions."""

from pathlib import Path
from typing import Generator

from fastapi.testclient import TestClient
import fitz  # type: ignore[import-untyped]
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import create_db_engine, get_db, init_db
from app.main import app
from app.models.enums import EpistemicType, ProcessingStatus
from app.models.paper import ExtractedSection, ResearchPaper
from app.models.user import User
from app.services.extraction_service import analyze_paper_science
from app.services.graph_service import (
    get_graph_node_neighborhood,
    rebuild_knowledge_graph,
)
from app.services.suggestions_service import (
    generate_research_suggestions,
    list_user_suggestions,
)


def test_graph_and_suggestions_unit(tmp_path: Path) -> None:
    """Service-level test for knowledge graph topology, ego neighborhood, and hypotheses."""
    db_file = tmp_path / "phase6_unit.db"
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=eng)
    Session = sessionmaker(bind=eng, autocommit=False, autoflush=False, expire_on_commit=False)

    with Session() as db:
        user = User(email="kg@example.edu", full_name="KG User", password_hash="hashed-placeholder")
        db.add(user)
        db.flush()

        p1 = ResearchPaper(
            user_id=user.id,
            original_filename="gnn_era5.pdf",
            storage_key="kg1.pdf",
            sha256_hash="c" * 64,
            file_size_bytes=2000,
            page_count=2,
            status=ProcessingStatus.COMPLETED,
            title="Graph Neural Networks on ERA5",
        )
        p1.sections = [
            ExtractedSection(
                section_name="abstract",
                content="We apply Graph Neural Network modeling with Transfer Learning for climate forecasting on ERA5.",
                page_start=1,
                page_end=1,
                sequence_index=0,
                char_count=96,
            ),
            ExtractedSection(
                section_name="limitations",
                content="Evaluation was restricted to sparse tropical stations.",
                page_start=2,
                page_end=2,
                sequence_index=1,
                char_count=53,
            ),
        ]

        p2 = ResearchPaper(
            user_id=user.id,
            original_filename="bert_pubmed.pdf",
            storage_key="kg2.pdf",
            sha256_hash="d" * 64,
            file_size_bytes=2100,
            page_count=2,
            status=ProcessingStatus.COMPLETED,
            title="BERT Fine-Tuning on PubMed",
        )
        p2.sections = [
            ExtractedSection(
                section_name="abstract",
                content="We use Fine-Tuning with BERT for healthcare diagnosis on PubMed datasets.",
                page_start=1,
                page_end=1,
                sequence_index=0,
                char_count=73,
            ),
            ExtractedSection(
                section_name="limitations",
                content="Evaluation was restricted to sparse tropical annotation sets.",
                page_start=2,
                page_end=2,
                sequence_index=1,
                char_count=61,
            ),
        ]

        db.add_all([p1, p2])
        db.commit()
        analyze_paper_science(db, p1)
        analyze_paper_science(db, p2)

        graph = rebuild_knowledge_graph(db, user.id)
        assert graph.stats.paper_count == 2
        assert graph.stats.entity_count >= 2
        assert graph.stats.total_edges >= 2
        assert graph.stats.connected_components >= 1
        assert graph.stats.backend in ("networkx", "builtin_adjacency")

        neighborhood = get_graph_node_neighborhood(db, user.id, f"paper:{p1.id}")
        assert neighborhood.center_node.id == f"paper:{p1.id}"
        assert len(neighborhood.neighbors) >= 1
        assert len(neighborhood.edges) >= 1

        generated = generate_research_suggestions(db, user.id)
        assert generated.papers_analyzed == 2
        assert generated.total_suggestions >= 1
        for sug in generated.suggestions:
            assert sug.epistemic_type == EpistemicType.FUTURE_HYPOTHESIS
            assert sug.requires_human_validation is True
            assert len(sug.supporting_paper_ids) >= 1

        fetched = list_user_suggestions(db, user.id)
        assert fetched.total_suggestions == generated.total_suggestions

    Base.metadata.drop_all(bind=eng)
    eng.dispose()


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase6_api.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(get_settings(), "UPLOAD_DIR", str(upload_dir))

    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=test_engine)
    TestingSession = sessionmaker(bind=test_engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Generator:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


def _pdf(title: str, body: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), f"{title}\n{body}")
    doc.set_metadata({"title": title, "creationDate": "D:20250101000000Z"})
    raw = doc.tobytes()
    doc.close()
    return raw


def test_graph_and_suggestions_api(api_client: TestClient) -> None:
    """End-to-end API flow for Knowledge Graph, neighborhoods, and Research Suggestions."""
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "kgapi@example.edu", "full_name": "KG API", "password": "strong-password-123"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    p1 = _pdf("GNN Climate", "Abstract\nGraph Neural Network with Transfer Learning on ERA5.\n")
    p2 = _pdf("CNN Vision", "Abstract\nCNN with Fine-Tuning on ImageNet.\n")
    up = api_client.post(
        "/api/v1/papers/upload",
        headers=headers,
        files=[("files", ("p1.pdf", p1, "application/pdf")), ("files", ("p2.pdf", p2, "application/pdf"))],
    )
    assert up.status_code == 201
    p1_id = up.json()["results"][0]["paper_id"]

    rebuilt = api_client.post("/api/v1/graph/rebuild", headers=headers)
    assert rebuilt.status_code == 200
    assert rebuilt.json()["stats"]["paper_count"] == 2
    assert rebuilt.json()["stats"]["total_edges"] >= 2

    fetched_graph = api_client.get("/api/v1/graph", headers=headers)
    assert fetched_graph.status_code == 200
    assert fetched_graph.json()["stats"]["total_nodes"] == rebuilt.json()["stats"]["total_nodes"]

    papers_only = api_client.get("/api/v1/graph?include_entities=false", headers=headers)
    assert papers_only.status_code == 200
    assert papers_only.json()["stats"]["entity_count"] == 0

    hood = api_client.get(f"/api/v1/graph/nodes/paper:{p1_id}", headers=headers)
    assert hood.status_code == 200
    assert hood.json()["center_node"]["id"] == f"paper:{p1_id}"

    missing_hood = api_client.get("/api/v1/graph/nodes/paper:99999", headers=headers)
    assert missing_hood.status_code == 404

    sug_gen = api_client.post("/api/v1/suggestions/generate", headers=headers)
    assert sug_gen.status_code == 200
    assert sug_gen.json()["total_suggestions"] >= 1

    sug_get = api_client.get("/api/v1/suggestions", headers=headers)
    assert sug_get.status_code == 200
    assert sug_get.json()["total_suggestions"] == sug_gen.json()["total_suggestions"]
