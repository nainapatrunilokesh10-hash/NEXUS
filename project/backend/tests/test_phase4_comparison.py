"""Phase 4 tests: semantic embeddings, clustering, comparison matrix, conflicts, and search."""

from pathlib import Path
from typing import Generator

from fastapi.testclient import TestClient
import fitz  # type: ignore[import-untyped]
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import create_db_engine, get_db, init_db
from app.main import app
from app.models.enums import EpistemicType, ProcessingStatus, RelationshipType
from app.models.intelligence import PaperRelationship
from app.models.paper import ExtractedSection, ResearchPaper
from app.models.user import User
from app.services.comparison_service import build_cross_paper_comparison
from app.services.embedding_service import semantic_search_sections
from app.services.extraction_service import analyze_paper_science


def test_embeddings_comparison_conflicts_and_search_unit(tmp_path: Path) -> None:
    """Service-level test covering TF-IDF embeddings, clusters, matrix, conflicts, and search."""
    db_file = tmp_path / "phase4_unit.db"
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=eng)
    Session = sessionmaker(bind=eng, autocommit=False, autoflush=False, expire_on_commit=False)

    with Session() as db:
        user = User(email="cmp@example.edu", full_name="Cmp User", password_hash="hashed-placeholder")
        db.add(user)
        db.flush()

        p1 = ResearchPaper(
            user_id=user.id,
            original_filename="gnn_era5.pdf",
            storage_key="p1.pdf",
            sha256_hash="1" * 64,
            file_size_bytes=2000,
            page_count=2,
            status=ProcessingStatus.COMPLETED,
            title="Graph Neural Networks for Climate Forecasting",
        )
        p1.sections = [
            ExtractedSection(
                section_name="abstract",
                content="We investigate Graph Neural Network models for climate forecasting on ERA5.",
                page_start=1,
                page_end=1,
                sequence_index=0,
                char_count=79,
            ),
            ExtractedSection(
                section_name="results",
                content="The Graph Neural Network outperforms LSTM baselines on ERA5 with lower RMSE.",
                page_start=2,
                page_end=2,
                sequence_index=1,
                char_count=76,
            ),
            ExtractedSection(
                section_name="limitations",
                content="Evaluation was restricted to sparse regional sensor networks.",
                page_start=2,
                page_end=2,
                sequence_index=2,
                char_count=61,
            ),
        ]

        p2 = ResearchPaper(
            user_id=user.id,
            original_filename="gnn_fail.pdf",
            storage_key="p2.pdf",
            sha256_hash="2" * 64,
            file_size_bytes=2100,
            page_count=2,
            status=ProcessingStatus.COMPLETED,
            title="Stress Testing Graph Neural Networks Under Extreme Weather",
        )
        p2.sections = [
            ExtractedSection(
                section_name="abstract",
                content="We evaluate Graph Neural Network robustness on ERA5 extreme climate events.",
                page_start=1,
                page_end=1,
                sequence_index=0,
                char_count=75,
            ),
            ExtractedSection(
                section_name="results",
                content="The Graph Neural Network underperforms LSTM during extreme anomalies with higher RMSE.",
                page_start=2,
                page_end=2,
                sequence_index=1,
                char_count=86,
            ),
            ExtractedSection(
                section_name="limitations",
                content="Evaluation was constrained by sparse regional sensor networks in tropical zones.",
                page_start=2,
                page_end=2,
                sequence_index=2,
                char_count=80,
            ),
        ]

        p3 = ResearchPaper(
            user_id=user.id,
            original_filename="nlp_bert.pdf",
            storage_key="p3.pdf",
            sha256_hash="3" * 64,
            file_size_bytes=1900,
            page_count=2,
            status=ProcessingStatus.COMPLETED,
            title="BERT Fine-Tuning for Biomedical Question Answering",
        )
        p3.sections = [
            ExtractedSection(
                section_name="abstract",
                content="We fine-tune BERT transformers for clinical question answering on PubMed datasets.",
                page_start=1,
                page_end=1,
                sequence_index=0,
                char_count=82,
            ),
            ExtractedSection(
                section_name="results",
                content="Fine-tuning BERT improves F1-score on PubMed QA benchmarks.",
                page_start=2,
                page_end=2,
                sequence_index=1,
                char_count=59,
            ),
        ]

        db.add_all([p1, p2, p3])
        db.commit()

        for p in (p1, p2, p3):
            analyze_paper_science(db, p)

        report = build_cross_paper_comparison(db, user.id)
        assert report.papers_analyzed == 3
        assert len(report.matrix_rows) == 3

        # Climate pair (p1, p2) should be more similar than climate-vs-biomedical (p1, p3)
        sim_mat = report.similarity_matrix.matrix
        assert sim_mat[0][1] > sim_mat[0][2]

        # Clustering yields 2 clusters for 3 distinct papers (2 climate, 1 biomedical)
        assert len(report.similarity_matrix.clusters) == 2

        # Frequency stats reflect actual corpus counts
        ds_freq = {item.name: item for item in report.dataset_frequency}
        assert ds_freq["ERA5"].count == 2
        assert ds_freq["PubMed"].count == 1

        # Repeated limitations across p1 and p2
        assert len(report.repeated_limitations) >= 1
        assert any(p1.id in lim.paper_ids and p2.id in lim.paper_ids for lim in report.repeated_limitations)

        # Opposing polarity on shared ERA5/GNN/RMSE surfaces a conflict candidate
        assert len(report.conflict_candidates) >= 1
        assert report.conflict_candidates[0].epistemic_type == EpistemicType.AI_INTERPRETATION

        # Persisted PaperRelationship records include SIMILAR_TO and CONTRADICTS
        rels = list(db.execute(select(PaperRelationship)).scalars().all())
        rel_types = {r.relationship_type for r in rels}
        assert RelationshipType.SIMILAR_TO in rel_types
        assert RelationshipType.CONTRADICTS in rel_types

        # Semantic search finds biomedical page accurately
        _backend, hits = semantic_search_sections(db, user.id, "biomedical PubMed BERT", top_k=5)
        assert len(hits) >= 1
        assert hits[0].paper_id == p3.id
        assert hits[0].page_number in (1, 2)

    Base.metadata.drop_all(bind=eng)
    eng.dispose()


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase4_api.db"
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


def test_comparison_and_search_api(api_client: TestClient) -> None:
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "cmpapi@example.edu", "full_name": "CMP API", "password": "strong-password-123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    p1 = _pdf("GNN Forecasting", "Abstract\nGraph Neural Network on ERA5.\nResults\nAchieved RMSE 1.2 and outperforms LSTM.\n")
    p2 = _pdf("LSTM Forecasting", "Abstract\nLSTM baseline on ERA5.\nResults\nAchieved RMSE 1.8 and fails under extremes.\n")

    up = api_client.post(
        "/api/v1/papers/upload",
        headers=headers,
        files=[("files", ("p1.pdf", p1, "application/pdf")), ("files", ("p2.pdf", p2, "application/pdf"))],
    )
    assert up.status_code == 201
    api_client.post("/api/v1/papers/analyze-all", headers=headers)

    emb = api_client.post("/api/v1/analysis/embeddings", headers=headers)
    assert emb.status_code == 200
    assert emb.json()["papers_embedded"] == 2

    cmp_res = api_client.get("/api/v1/analysis/compare", headers=headers)
    assert cmp_res.status_code == 200
    assert cmp_res.json()["papers_analyzed"] == 2

    sim_res = api_client.get("/api/v1/analysis/similarity", headers=headers)
    assert sim_res.status_code == 200
    assert len(sim_res.json()["matrix"]) == 2

    cls_res = api_client.get("/api/v1/analysis/clusters", headers=headers)
    assert cls_res.status_code == 200
    assert len(cls_res.json()) >= 1

    search_res = api_client.get("/api/v1/search?q=ERA5%20RMSE", headers=headers)
    assert search_res.status_code == 200
    assert search_res.json()["total_hits"] >= 1
