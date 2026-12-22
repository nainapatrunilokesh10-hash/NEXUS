"""Phase 5 tests: Evidence Explorer filtering, grounded Q&A abstention, and gap discovery."""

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
from app.services.evidence_service import ask_grounded_question, list_user_evidence
from app.services.extraction_service import analyze_paper_science
from app.services.opportunity_service import discover_corpus_opportunities


def test_evidence_and_opportunities_unit(tmp_path: Path) -> None:
    """Verify evidence filtering, grounded citations/abstention, and corpus-scoped opportunities."""
    db_file = tmp_path / "phase5_unit.db"
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=eng)
    Session = sessionmaker(bind=eng, autocommit=False, autoflush=False, expire_on_commit=False)

    with Session() as db:
        user = User(email="opp@example.edu", full_name="Opp User", password_hash="hashed-placeholder")
        db.add(user)
        db.flush()

        p1 = ResearchPaper(
            user_id=user.id,
            original_filename="gnn_era5.pdf",
            storage_key="op1.pdf",
            sha256_hash="a" * 64,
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
            ExtractedSection(
                section_name="future_work",
                content="Future work should explore tropical generalization across diverse benchmarks.",
                page_start=2,
                page_end=2,
                sequence_index=2,
                char_count=77,
            ),
        ]

        p2 = ResearchPaper(
            user_id=user.id,
            original_filename="bert_pubmed.pdf",
            storage_key="op2.pdf",
            sha256_hash="b" * 64,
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
                content="Results are constrained by sparse tropical annotation coverage.",
                page_start=2,
                page_end=2,
                sequence_index=1,
                char_count=63,
            ),
            ExtractedSection(
                section_name="future_work",
                content="Future research should address tropical domain adaptation.",
                page_start=2,
                page_end=2,
                sequence_index=2,
                char_count=58,
            ),
        ]

        db.add_all([p1, p2])
        db.commit()

        analyze_paper_science(db, p1)
        analyze_paper_science(db, p2)

        # Evidence Explorer filtering
        ev_all = list_user_evidence(db, user.id)
        assert ev_all.total >= 6
        assert ev_all.counts_by_epistemic_type.get(EpistemicType.EXTRACTED_FACT.value, 0) == ev_all.total

        ev_era5 = list_user_evidence(db, user.id, search="ERA5")
        assert ev_era5.total >= 1
        assert all(item.paper_id == p1.id for item in ev_era5.items)

        # Grounded Q&A returns cited excerpts
        ans = ask_grounded_question(db, user.id, "Which papers evaluated ERA5 climate forecasting?")
        assert ans.grounded is True
        assert ans.mode == "extractive_fallback"
        assert len(ans.citations) >= 1
        assert ans.citations[0].paper_id == p1.id

        # Grounded Q&A abstains cleanly on completely unrelated query
        abstain = ask_grounded_question(db, user.id, "quantum superconductivity niobium resonator")
        assert abstain.grounded is False
        assert abstain.mode == "abstained"
        assert abstain.citations == []

        # Opportunity Discovery detects multiple real corpus signals
        disc = discover_corpus_opportunities(db, user.id)
        assert disc.papers_analyzed == 2
        assert disc.total_opportunities >= 4
        categories = {o.category for o in disc.opportunities}
        assert "missing_combination" in categories
        assert "repeated_limitation" in categories
        assert "converged_future_work" in categories
        for opp in disc.opportunities:
            assert len(opp.supporting_paper_ids) >= 1
            assert "uploaded" in opp.analysis_limitations.lower()
            assert opp.suggested_direction

    Base.metadata.drop_all(bind=eng)
    eng.dispose()


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase5_api.db"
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


def test_evidence_and_opportunities_api(api_client: TestClient) -> None:
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "ev@example.edu", "full_name": "EV User", "password": "strong-password-123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    p1 = _pdf("GNN Climate", "Abstract\nGraph Neural Network with Transfer Learning on ERA5.\nFuture Work\nExplore robustness.\n")
    p2 = _pdf("CNN Vision", "Abstract\nCNN with Fine-Tuning on ImageNet.\nFuture Work\nExplore robustness across domains.\n")
    api_client.post(
        "/api/v1/papers/upload",
        headers=headers,
        files=[("files", ("p1.pdf", p1, "application/pdf")), ("files", ("p2.pdf", p2, "application/pdf"))],
    )
    api_client.post("/api/v1/papers/analyze-all", headers=headers)

    ev = api_client.get("/api/v1/evidence", headers=headers)
    assert ev.status_code == 200
    assert ev.json()["total"] >= 2

    ask = api_client.post(
        "/api/v1/evidence/ask",
        headers=headers,
        json={"question": "What dataset was used for climate?", "top_k": 3},
    )
    assert ask.status_code == 200
    assert ask.json()["grounded"] is True

    disc = api_client.post("/api/v1/opportunities/discover", headers=headers)
    assert disc.status_code == 200
    assert disc.json()["total_opportunities"] >= 2

    fetched = api_client.get("/api/v1/opportunities", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["total_opportunities"] == disc.json()["total_opportunities"]
