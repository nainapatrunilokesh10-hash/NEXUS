"""REST routes for loading demo papers and exporting corpus reports."""

from typing import Any, Dict

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services.demo_and_export_service import (
    build_markdown_report,
    load_demo_corpus,
    serialize_json_report,
)

router = APIRouter(tags=["Demo Corpus & Export"])


@router.post(
    "/papers/load-demo",
    summary="Load 3 sample scientific papers and run the full NEXUS pipeline",
)
def load_demo(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Seed an idempotent 3-paper demo corpus for immediate end-to-end exploration."""
    return load_demo_corpus(db, current_user.id)


@router.get(
    "/export/report",
    summary="Export the current user's research intelligence report (JSON or Markdown)",
)
def export_report(
    report_format: str = Query(default="markdown", alias="format", pattern="^(json|markdown)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Download a structured summary of papers, DNA, opportunities, and hypotheses."""
    if report_format == "json":
        payload = serialize_json_report(db, current_user.id)
        return Response(
            content=payload,
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="nexus-report.json"'},
        )
    markdown = build_markdown_report(db, current_user.id)
    return PlainTextResponse(
        content=markdown,
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="nexus-report.md"'},
    )
