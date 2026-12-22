"""Phase 3 tests: scientific extraction, entity linking, Research DNA, evidence, and DNA diff."""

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
from app.models.enums import EpistemicType, ExtractionMode, ProcessingStatus
from app.models.paper import ExtractedSection, ResearchPaper
from app.models.user import User
from app.services.dna_service import compare_paper_dna
from app.services.extraction_service import analyze_paper_science


def _make_paper_pdf(title: str, authors: str, pages_text: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages_text:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    doc.set_metadata({"title": title, "author": authors, "creationDate": "D:20250601100000Z"})
    raw = doc.tobytes()
    doc.close()
    return raw


def test_heuristic_extraction_dna_and_evidence_unit(tmp_path: Path) -> None:
    """Service-level test verifying Research DNA, entities, evidence page links, and diff."""
    db_file = tmp_path / "phase3_unit.db"
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=eng)
    Session = sessionmaker(bind=eng, autocommit=False, autoflush=False, expire_on_commit=False)

    with Session() as db:
        user = User(email="sci@example.edu", full_name="Sci User", password_hash="hashed-placeholder")
        db.add(user)
        db.flush()

        p1 = ResearchPaper(
            user_id=user.id,
            original_filename="climate_gat.pdf",
            storage_key="u1.pdf",
            sha256_hash="1" * 64,
            file_size_bytes=2000,
            page_count=3,
            status=ProcessingStatus.COMPLETED,
            title="Graph Attention Networks for Climate Forecasting",
        )
        p1.sections = [
            ExtractedSection(
                section_name="abstract",
                content="We investigate Graph Attention Network models for climate forecasting on ERA5 and NOAA datasets.",
                page_start=1,
                page_end=1,
                sequence_index=0,
                char_count=96,
            ),
            ExtractedSection(
                section_name="methodology",
                content="We construct a spatiotemporal Graph Attention Network with Huber loss using 5-fold validation.",
                page_start=2,
                page_end=2,
                sequence_index=1,
                char_count=94,
            ),
            ExtractedSection(
                section_name="results",
                content="Our model achieved RMSE of 1.42 compared to 1.89 for the LSTM baseline.",
                page_start=2,
                page_end=2,
                sequence_index=2,
                char_count=71,
            ),
            ExtractedSection(
                section_name="limitations",
                content="Evaluation was limited to temperate regions with dense sensor coverage.",
                page_start=3,
                page_end=3,
                sequence_index=3,
                char_count=71,
            ),
        ]

        p2 = ResearchPaper(
            user_id=user.id,
            original_filename="climate_transformer.pdf",
            storage_key="u2.pdf",
            sha256_hash="2" * 64,
            file_size_bytes=2200,
            page_count=2,
            status=ProcessingStatus.COMPLETED,
            title="Transformer Models for Time-Series Climate Forecasting",
        )
        p2.sections = [
            ExtractedSection(
                section_name="abstract",
                content="We propose a Transformer for climate forecasting evaluated on the ERA5 dataset using MAE and RMSE.",
                page_start=1,
                page_end=1,
                sequence_index=0,
                char_count=96,
            ),
            ExtractedSection(
                section_name="future_work",
                content="Future work should explore transfer learning for sparse tropical regions.",
                page_start=2,
                page_end=2,
                sequence_index=1,
                char_count=73,
            ),
        ]

        db.add_all([p1, p2])
        db.commit()

        analyze_paper_science(db, p1)
        analyze_paper_science(db, p2)

        assert p1.dna is not None
        assert p1.dna.extraction_mode == ExtractionMode.HEURISTIC
        assert "Graph Attention Network" in p1.dna.algorithms
        assert "ERA5" in p1.dna.datasets
        assert "NOAA" in p1.dna.datasets
        assert "RMSE" in p1.dna.evaluation_metrics
        assert "future_directions" in p1.dna.missing_fields
        assert len(p1.evidence_items) >= 4
        assert all(ev.epistemic_type == EpistemicType.EXTRACTED_FACT for ev in p1.evidence_items)
        assert any(ev.page_number == 2 and ev.field_name == "evaluation_metric" for ev in p1.evidence_items)

        diff = compare_paper_dna(db, user.id, [p1.id, p2.id])
        assert "ERA5" in diff.shared_datasets
        assert "RMSE" in diff.shared_metrics
        alg_diff = next(d for d in diff.field_diffs if d.field_name == "algorithms")
        assert "Transformer" in alg_diff.unique_by_paper[str(p2.id)]
        assert "Graph Attention Network" in alg_diff.unique_by_paper[str(p1.id)]

    Base.metadata.drop_all(bind=eng)
    eng.dispose()


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase3_api.db"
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


def test_dna_and_compare_api_endpoints(api_client: TestClient) -> None:
    """End-to-end API flow: upload 2 papers -> analyze all -> fetch DNA -> compare DNA."""
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "dna@example.edu", "full_name": "DNA Tester", "password": "strong-password-123"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    pdf_one = _make_paper_pdf(
        "GNN Climate Model",
        "Alice Ray",
        [
            "Abstract\nWe investigate Graph Attention Network models for climate forecasting on ERA5.\n",
            "Methodology\nWe train a spatiotemporal Graph Attention Network with Huber loss.\nResults\nAchieved RMSE of 1.42.\n",
            "Limitations\nLimited to temperate sensor networks.\n",
        ],
    )
    pdf_two = _make_paper_pdf(
        "Transformer Climate Model",
        "Bob Lin",
        [
            "Abstract\nWe propose a Transformer model for climate forecasting evaluated on ERA5 and NOAA.\n",
            "Results\nOur Transformer achieved RMSE of 1.38 and MAE of 0.91.\nFuture Work\nFuture work should test transfer learning.\n",
        ],
    )

    up = api_client.post(
        "/api/v1/papers/upload",
        headers=headers,
        files=[
            ("files", ("gnn.pdf", pdf_one, "application/pdf")),
            ("files", ("transformer.pdf", pdf_two, "application/pdf")),
        ],
    )
    assert up.status_code == 201
    assert up.json()["uploaded_count"] == 2
    paper_ids = [r["paper_id"] for r in up.json()["results"]]

    batch = api_client.post("/api/v1/papers/analyze-all", headers=headers)
    assert batch.status_code == 200
    assert batch.json()["processed_count"] == 2

    analysis = api_client.get(f"/api/v1/papers/{paper_ids[0]}/analysis", headers=headers)
    assert analysis.status_code == 200
    body = analysis.json()
    assert "Graph Attention Network" in body["dna"]["algorithms"]
    assert len(body["evidence"]) > 0

    dna_only = api_client.get(f"/api/v1/papers/{paper_ids[1]}/dna", headers=headers)
    assert dna_only.status_code == 200
    assert "Transformer" in dna_only.json()["algorithms"]

    cmp_res = api_client.post("/api/v1/dna/compare", headers=headers, json={"paper_ids": paper_ids})
    assert cmp_res.status_code == 200
    cmp_data = cmp_res.json()
    assert "ERA5" in cmp_data["shared_datasets"]
    assert "RMSE" in cmp_data["shared_metrics"]
    assert cmp_data["epistemic_type"] == "cross_paper_pattern"
