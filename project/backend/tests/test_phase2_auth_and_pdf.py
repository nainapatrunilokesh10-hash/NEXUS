"""Phase 2 tests: authentication, user isolation, multi-PDF upload, extraction & CRUD."""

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


def _build_scientific_pdf_bytes() -> bytes:
    """Generate a valid 3-page synthetic academic PDF in memory for testing."""
    doc = fitz.open()

    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        (
            "Adaptive Graph Networks for Climate Forecasting\n"
            "Abstract\n"
            "This study investigates graph neural networks for regional temperature forecasting.\n"
            "We evaluate accuracy across two meteorological benchmarks.\n"
            "1. Introduction\n"
            "Accurate regional climate forecasting remains challenging under extreme events.\n"
            "Prior statistical baselines fail to capture multi-scale spatial dependencies.\n"
        ),
    )

    page2 = doc.new_page()
    page2.insert_text(
        (72, 72),
        (
            "2. Methodology\n"
            "We construct a spatiotemporal Graph Attention Network trained with Huber loss.\n"
            "3. Experiments\n"
            "Experiments were executed on ERA5 and NOAA station datasets using 5-fold validation.\n"
            "4. Results\n"
            "Our model achieved RMSE of 1.42 C compared to 1.89 C for the LSTM baseline.\n"
        ),
    )

    page3 = doc.new_page()
    page3.insert_text(
        (72, 72),
        (
            "5. Limitations\n"
            "Evaluation was limited to temperate regions with dense sensor coverage.\n"
            "6. Future Work\n"
            "Future work should evaluate transfer learning across sparse tropical regions.\n"
            "7. Conclusion\n"
            "Graph attention improves regional forecast accuracy on the tested benchmarks.\n"
        ),
    )

    doc.set_metadata(
        {
            "title": "Adaptive Graph Networks for Climate Forecasting",
            "author": "Jane Doe; John Smith",
            "creationDate": "D:20250410120000Z",
        }
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture()
def client_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    """Yield a FastAPI TestClient wired to an isolated temp SQLite DB and upload folder."""
    db_file = tmp_path / "phase2_test.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(upload_dir))

    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(target_engine=test_engine)
    TestingSessionLocal = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def override_get_db() -> Generator:
        db = TestingSessionLocal()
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


def _register_and_get_headers(client: TestClient, email: str, name: str = "Test Researcher") -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": name,
            "password": "secure-password-123",
            "institution": "NEXUS Test Lab",
        },
    )
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_auth_lifecycle(client_ctx: TestClient) -> None:
    """Registration, duplicate rejection, JSON login, OAuth2 token, and /me work."""
    # Unauthorized without token
    assert client_ctx.get("/api/v1/auth/me").status_code == 401

    headers = _register_and_get_headers(client_ctx, "ada@example.edu", "Ada Lovelace")

    # Duplicate email returns 409
    dup = client_ctx.post(
        "/api/v1/auth/register",
        json={
            "email": "ADA@example.edu",
            "full_name": "Duplicate Ada",
            "password": "secure-password-123",
        },
    )
    assert dup.status_code == 409

    # Wrong password returns 401
    bad_login = client_ctx.post(
        "/api/v1/auth/login",
        json={"email": "ada@example.edu", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    # Valid JSON login
    good_login = client_ctx.post(
        "/api/v1/auth/login",
        json={"email": "ada@example.edu", "password": "secure-password-123"},
    )
    assert good_login.status_code == 200
    assert "access_token" in good_login.json()

    # Valid OAuth2 form login (Swagger Authorize)
    form_login = client_ctx.post(
        "/api/v1/auth/token",
        data={"username": "ada@example.edu", "password": "secure-password-123"},
    )
    assert form_login.status_code == 200
    assert form_login.json()["token_type"] == "bearer"

    # Protected /me endpoint
    me = client_ctx.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.edu"
    assert "password_hash" not in me.json()


def test_batch_upload_extraction_isolation_and_crud(client_ctx: TestClient) -> None:
    """Batch upload handles valid, duplicate, invalid, empty, and corrupt PDFs properly."""
    headers_a = _register_and_get_headers(client_ctx, "user_a@example.edu", "Researcher A")
    headers_b = _register_and_get_headers(client_ctx, "user_b@example.edu", "Researcher B")

    valid_pdf = _build_scientific_pdf_bytes()
    corrupt_pdf = b"%PDF-1.7\nthis is definitely corrupted garbage bytes"
    fake_pdf = b"plain text masquerading as a pdf"
    empty_pdf = b""

    upload_res = client_ctx.post(
        "/api/v1/papers/upload",
        headers=headers_a,
        files=[
            ("files", ("climate_gnn.pdf", valid_pdf, "application/pdf")),
            ("files", ("climate_gnn_copy.pdf", valid_pdf, "application/pdf")),
            ("files", ("not_a_pdf.pdf", fake_pdf, "application/pdf")),
            ("files", ("empty.pdf", empty_pdf, "application/pdf")),
            ("files", ("corrupt.pdf", corrupt_pdf, "application/pdf")),
        ],
    )
    assert upload_res.status_code == 201, upload_res.text
    summary = upload_res.json()
    assert summary["total_files"] == 5
    assert summary["uploaded_count"] == 1
    assert summary["duplicate_count"] == 1
    assert summary["rejected_count"] == 2
    assert summary["failed_count"] == 1

    outcomes = {item["filename"]: item for item in summary["results"]}
    assert outcomes["climate_gnn.pdf"]["outcome"] == "uploaded"
    assert outcomes["climate_gnn_copy.pdf"]["outcome"] == "duplicate"
    assert outcomes["not_a_pdf.pdf"]["outcome"] == "rejected"
    assert outcomes["empty.pdf"]["outcome"] == "rejected"
    assert outcomes["corrupt.pdf"]["outcome"] == "failed"

    paper_id = outcomes["climate_gnn.pdf"]["paper_id"]
    assert paper_id is not None

    # Inspect extracted detail and academic section detection
    detail_res = client_ctx.get(f"/api/v1/papers/{paper_id}", headers=headers_a)
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["title"] == "Adaptive Graph Networks for Climate Forecasting"
    assert detail["authors"] == ["Jane Doe", "John Smith"]
    assert detail["publication_year"] == 2025
    assert detail["page_count"] == 3
    assert detail["status"] == "completed"
    section_names = {s["section_name"] for s in detail["sections"]}
    assert {"abstract", "introduction", "methodology", "experiments", "results", "limitations", "future_work", "conclusion"}.issubset(
        section_names
    )

    # Confirm page mapping accuracy
    sec_by_name = {s["section_name"]: s for s in detail["sections"]}
    assert sec_by_name["abstract"]["page_start"] == 1
    assert sec_by_name["methodology"]["page_start"] == 2
    assert sec_by_name["limitations"]["page_start"] == 3

    # List & search filter
    list_res = client_ctx.get("/api/v1/papers?search=Climate", headers=headers_a)
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1

    # Status polling endpoint
    status_res = client_ctx.get(f"/api/v1/papers/{paper_id}/status", headers=headers_a)
    assert status_res.status_code == 200
    assert status_res.json()["progress_pct"] == 100

    # Reprocess endpoint is idempotent
    reproc_res = client_ctx.post(f"/api/v1/papers/{paper_id}/reprocess", headers=headers_a)
    assert reproc_res.status_code == 200
    assert len(reproc_res.json()["sections"]) == len(detail["sections"])

    # Strict user isolation: user B cannot access or delete user A's paper
    assert client_ctx.get(f"/api/v1/papers/{paper_id}", headers=headers_b).status_code == 404
    assert client_ctx.delete(f"/api/v1/papers/{paper_id}", headers=headers_b).status_code == 404

    # Delete removes DB record and stored PDF file
    del_res = client_ctx.delete(f"/api/v1/papers/{paper_id}", headers=headers_a)
    assert del_res.status_code == 200
    assert del_res.json()["file_removed"] is True
    assert client_ctx.get(f"/api/v1/papers/{paper_id}", headers=headers_a).status_code == 404
