"""Tests for demo corpus loading and Markdown/JSON report exports."""

from pathlib import Path
from typing import Generator

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import create_db_engine, get_db, init_db
from app.main import app


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase7_api.db"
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


def test_load_demo_and_export_reports(api_client: TestClient) -> None:
    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "demo@example.edu", "full_name": "Demo User", "password": "strong-password-123"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # First load creates 3 demo papers and runs full pipeline
    first = api_client.post("/api/v1/papers/load-demo", headers=headers)
    assert first.status_code == 200
    assert first.json()["created_count"] == 3
    assert first.json()["skipped_count"] == 0

    # Second load is idempotent
    second = api_client.post("/api/v1/papers/load-demo", headers=headers)
    assert second.status_code == 200
    assert second.json()["created_count"] == 0
    assert second.json()["skipped_count"] == 3

    # Export JSON
    json_res = api_client.get("/api/v1/export/report?format=json", headers=headers)
    assert json_res.status_code == 200
    assert "application/json" in json_res.headers["content-type"]
    data = json_res.json()
    assert data["summary"]["total_papers"] == 3
    assert data["summary"]["total_opportunities"] >= 1
    assert data["summary"]["total_suggestions"] >= 1

    # Export Markdown
    md_res = api_client.get("/api/v1/export/report?format=markdown", headers=headers)
    assert md_res.status_code == 200
    assert "NEXUS Research Intelligence Report" in md_res.text
