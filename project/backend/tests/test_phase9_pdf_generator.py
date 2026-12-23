"""Phase 9 tests: FastAPI + Pillow PDF Generator (photos to PDF)."""

import io
from pathlib import Path
from typing import Generator

from fastapi.testclient import TestClient
import fitz  # type: ignore[import-untyped]
from PIL import Image
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import create_db_engine, get_db, init_db
from app.main import app


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase9.db"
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


def _make_image(fmt: str, mode: str = "RGB", size: tuple[int, int] = (400, 300)) -> bytes:
    color = (40, 120, 220, 180) if mode == "RGBA" else (40, 120, 220)
    img = Image.new(mode, size, color)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_pdf_generator_multi_photo_and_validation(api_client: TestClient) -> None:
    """Convert multiple images (including RGBA PNG) into a valid multi-page PDF."""
    # Unauthenticated request must be rejected
    unauth = api_client.post(
        "/api/v1/pdf-generator/convert",
        files=[("files", ("a.png", _make_image("PNG"), "image/png"))],
    )
    assert unauth.status_code == 401

    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "pdfgen@example.edu", "full_name": "PDF Gen", "password": "strong-password-123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    png_rgba = _make_image("PNG", mode="RGBA", size=(500, 300))
    jpg_img = _make_image("JPEG", mode="RGB", size=(300, 500))

    res = api_client.post(
        "/api/v1/pdf-generator/convert",
        headers=headers,
        files=[
            ("files", ("slide1.png", png_rgba, "image/png")),
            ("files", ("photo2.jpg", jpg_img, "image/jpeg")),
        ],
        data={
            "page_size": "a4",
            "orientation": "auto",
            "output_filename": "my research scans",
        },
    )
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/pdf")
    assert res.headers["x-page-count"] == "2"
    assert "my_research_scans.pdf" in res.headers["content-disposition"]
    assert res.content.startswith(b"%PDF-")

    doc = fitz.open(stream=res.content, filetype="pdf")
    assert doc.page_count == 2
    doc.close()

    # Original page size mode works too
    orig_res = api_client.post(
        "/api/v1/pdf-generator/convert",
        headers=headers,
        files=[("files", ("single.png", png_rgba, "image/png"))],
        data={"page_size": "original", "orientation": "auto", "output_filename": "orig"},
    )
    assert orig_res.status_code == 200
    assert orig_res.headers["x-page-count"] == "1"

    # Reject non-image files cleanly
    bad = api_client.post(
        "/api/v1/pdf-generator/convert",
        headers=headers,
        files=[("files", ("not_image.txt", b"hello world", "text/plain"))],
    )
    assert bad.status_code == 422
