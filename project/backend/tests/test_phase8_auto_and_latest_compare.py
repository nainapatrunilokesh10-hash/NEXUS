"""Phase 8 tests: 12-aspect comparison, negation-aware conflicts, Gemini/SciSpace auto & latest compare."""

from datetime import datetime, timedelta, timezone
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
from app.schemas.comparison import ExternalPaperCandidate
from app.services.comparison_service import _polarity
from app.services.external_research_service import (
    _GeminiLatestSynthesis,
    search_recent_papers,
)


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase8.db"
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
    doc.set_metadata({"title": title, "creationDate": "D:20261201000000Z"})
    raw = doc.tobytes()
    doc.close()
    return raw


def test_negation_aware_polarity() -> None:
    """Negated negative phrasing must not be falsely flagged as negative polarity."""
    assert _polarity("The Transformer does not degrade on long sequences.") >= 0
    assert _polarity("The model fails to outperform the baseline.") == -1
    assert _polarity("Graph Neural Network outperforms LSTM on ERA5.") == 1


def test_auto_compare_all_aspects_and_dna_partial_overlaps(
    api_client: TestClient,
) -> None:
    """Upload triggers auto-compare; comparison covers all 12 aspects and partial DNA overlaps."""
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "p8@example.edu", "full_name": "Phase Eight", "password": "strong-password-123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Check integration status endpoint
    int_res = api_client.get("/api/v1/analysis/integrations", headers=headers)
    assert int_res.status_code == 200
    assert int_res.json()["max_recent_window_days"] == 60

    p1 = _pdf(
        "Paper One GNN Climate",
        "Abstract\nWe investigate Graph Neural Network forecasting on ERA5.\n"
        "Methodology\nWe train a spatiotemporal Graph Neural Network model.\n"
        "Experiments\nTrained on ERA5 with 5-fold cross-validation using RMSE.\n"
        "Results\nAchieved lower RMSE than LSTM baselines.\n"
        "Limitations\nLimited to sparse regional stations.\n"
        "Future Work\nFuture research should evaluate global coverage.\n",
    )
    p2 = _pdf(
        "Paper Two GNN NOAA",
        "Abstract\nWe evaluate Graph Neural Network forecasting on ERA5 and NOAA.\n"
        "Results\nImproves MAE and RMSE on NOAA benchmarks.\n",
    )
    p3 = _pdf(
        "Paper Three BERT NLP",
        "Abstract\nWe fine-tune BERT Transformer on PubMed for clinical QA.\n"
        "Results\nAchieves higher F1-score on PubMed.\n",
    )

    up1 = api_client.post(
        "/api/v1/papers/upload",
        headers=headers,
        files=[("files", ("p1.pdf", p1, "application/pdf"))],
    )
    assert up1.status_code == 201
    r1 = up1.json()["results"][0]
    assert r1["auto_analysis_completed"] is True
    assert r1["auto_compared_count"] == 0

    up2 = api_client.post(
        "/api/v1/papers/upload",
        headers=headers,
        files=[("files", ("p2.pdf", p2, "application/pdf"))],
    )
    assert up2.status_code == 201
    r2 = up2.json()["results"][0]
    assert r2["auto_analysis_completed"] is True
    assert r2["auto_compared_count"] == 1
    assert r2["auto_compare_summary"]

    up3 = api_client.post(
        "/api/v1/papers/upload",
        headers=headers,
        files=[("files", ("p3.pdf", p3, "application/pdf"))],
    )
    assert up3.status_code == 201
    id1, id2, id3 = r1["paper_id"], r2["paper_id"], up3.json()["results"][0]["paper_id"]

    # Corpus comparison includes all 12 aspect coverage items and enriched matrix rows
    cmp_res = api_client.get("/api/v1/analysis/compare", headers=headers)
    assert cmp_res.status_code == 200
    cmp_data = cmp_res.json()
    assert len(cmp_data["aspect_coverage"]) == 12
    assert cmp_data["matrix_rows"][0]["completeness_score"] > 0
    assert "research_problem" in cmp_data["matrix_rows"][0]
    assert "experimental_setup" in cmp_data["matrix_rows"][0]
    assert "results_summary" in cmp_data["matrix_rows"][0]
    assert "future_directions" in cmp_data["matrix_rows"][0]

    # 3-paper DNA compare omits empty fields, uses unified 12-aspect completeness, and includes partial overlaps
    dna_res = api_client.post(
        "/api/v1/dna/compare",
        headers=headers,
        json={"paper_ids": [id1, id2, id3]},
    )
    assert dna_res.status_code == 200
    dna_data = dna_res.json()
    assert all(d["coverage_count"] > 0 for d in dna_data["field_diffs"])
    assert all(d["meaning"] for d in dna_data["field_diffs"])
    assert len(dna_data["completeness_by_paper"]) == 3
    # Completeness in DNA compare MUST match Comparison Matrix exactly
    for row in cmp_data["matrix_rows"]:
        assert dna_data["completeness_by_paper"][str(row["paper_id"])] == row["completeness_score"]
    ds_diff = next(d for d in dna_data["field_diffs"] if d["field_name"] == "datasets")
    assert "ERA5" in ds_diff["partial_overlaps"]
    assert ds_diff["partial_overlaps"]["ERA5"] == sorted([id1, id2])

    # Auto-compare returns ONLY valid non-null comparisons with meaning, reason, and exact overlap %
    auto_res = api_client.post(f"/api/v1/papers/{id2}/auto-compare", headers=headers)
    assert auto_res.status_code == 200
    auto_data = auto_res.json()
    assert auto_data["existing_papers_count"] == 2
    assert auto_data["valid_aspects_compared"] == len(auto_data["aspect_comparisons"])
    assert len(auto_data["aspect_comparisons"]) >= 1
    for row in auto_data["aspect_comparisons"]:
        assert row["target_value"]
        assert "not extracted" not in row["target_value"].lower()
        assert row["meaning"]
        assert row["reason"]


def test_latest_papers_strict_two_month_window(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Latest-paper comparison enforces max 60 days and integrates SciSpace + Gemini synthesis."""
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "latest@example.edu", "full_name": "Latest User", "password": "strong-password-123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    p1 = _pdf(
        "Climate GNN Study",
        "Abstract\nGraph Neural Network climate forecasting on ERA5.\nResults\nLower RMSE than LSTM.\n",
    )
    up = api_client.post(
        "/api/v1/papers/upload",
        headers=headers,
        files=[("files", ("climate.pdf", p1, "application/pdf"))],
    )
    paper_id = up.json()["results"][0]["paper_id"]

    # Reject windows > 60 days (2 months)
    bad = api_client.post(f"/api/v1/papers/{paper_id}/compare-latest?max_days=90", headers=headers)
    assert bad.status_code == 422

    today = datetime.now(timezone.utc).date()
    recent_date = today - timedelta(days=15)
    old_date = today - timedelta(days=120)

    # Verify SciSpace filter drops papers older than 60 days AND unrelated zero-relevance papers
    settings = get_settings()
    monkeypatch.setattr(settings, "SCISPACE_API_KEY", "test-scispace-key")
    monkeypatch.setattr(settings, "ENABLE_EXTERNAL_FALLBACK_APIS", False)

    class _FakeResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "papers": [
                    {
                        "id": "ss-new",
                        "title": "Recent Graph Attention Weather Forecasting",
                        "authors": ["A. Researcher"],
                        "published_date": recent_date.isoformat(),
                        "abstract": "We propose a Graph Attention Network on ERA5 achieving lower RMSE.",
                        "url": "https://example.org/new",
                    },
                    {
                        "id": "ss-unrelated",
                        "title": "Quantum Cryptography Protocols for Banking",
                        "authors": ["C. Researcher"],
                        "published_date": recent_date.isoformat(),
                        "abstract": "An unrelated study on lattice signatures for retail payments.",
                    },
                    {
                        "id": "ss-old",
                        "title": "Old Climate Model Paper",
                        "authors": ["B. Researcher"],
                        "published_date": old_date.isoformat(),
                        "abstract": "An older climate paper outside the 2-month window.",
                    },
                ]
            }

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def get(self, *args, **kwargs):
            return _FakeResp()

    monkeypatch.setattr("app.services.external_research_service.httpx.Client", _FakeClient)

    hits, src, _start, _end, clamped = search_recent_papers("Graph Neural Network ERA5", max_days=60, limit=5)
    assert src == "scispace"
    assert clamped == 60
    assert len(hits) == 1
    assert hits[0].paper_id == "ss-new"
    assert hits[0].days_old <= 60

    # Mock Gemini synthesis for compare-latest endpoint
    def _fake_gemini(prompt, schema_cls, system_prompt=None):
        return _GeminiLatestSynthesis(
            overall_summary="Gemini compared the uploaded PDF against 1 recent SciSpace paper.",
            novelty_assessment="Uploaded paper remains competitive; recent work adds Graph Attention.",
            advancements_in_latest=["Graph Attention Network evaluated on ERA5."],
            recommended_followups=["Benchmark Graph Attention against your GNN baseline."],
        )

    monkeypatch.setattr("app.services.external_research_service.invoke_structured_gemini", _fake_gemini)

    res = api_client.post(f"/api/v1/papers/{paper_id}/compare-latest?max_days=60", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["discovery_source"] == "scispace"
    assert data["synthesis_mode"] == "gemini"
    assert data["latest_papers_found"] == 1
    assert data["max_days"] == 60
    assert data["valid_aspects_compared"] == len(data["aspect_comparisons"])
    assert len(data["aspect_comparisons"]) >= 1
    assert all(r["meaning"] and r["reason"] for r in data["aspect_comparisons"])
    assert "Graph Attention" in data["novelty_assessment"]
