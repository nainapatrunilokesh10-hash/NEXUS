"""Evidence Explorer querying and grounded RAG Q&A service."""

import json
import logging
from typing import Dict, List

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.enums import EpistemicType
from app.models.intelligence import Evidence
from app.models.paper import ExtractedSection, ResearchPaper
from app.schemas.evidence import (
    EvidenceAskResponse,
    EvidenceCitation,
    EvidenceListResponse,
    EvidenceRecordResponse,
)
from app.services.embedding_service import semantic_search_sections
from app.services.llm_client import invoke_structured_llm, wrap_untrusted_document

logger = logging.getLogger(__name__)

_MIN_GROUNDED_SCORE = 0.08


class _LLMAnswerPayload(BaseModel):
    answer: str


def list_user_evidence(
    db: Session,
    user_id: int,
    paper_id: int | None = None,
    field_name: str | None = None,
    epistemic_type: EpistemicType | None = None,
    search: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> EvidenceListResponse:
    """Return filtered, paginated evidence records belonging to the authenticated user."""
    base_filters = [ResearchPaper.user_id == user_id]
    if paper_id is not None:
        base_filters.append(Evidence.paper_id == paper_id)
    if field_name and field_name.strip():
        base_filters.append(Evidence.field_name == field_name.strip())
    if epistemic_type is not None:
        base_filters.append(Evidence.epistemic_type == epistemic_type)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        base_filters.append(
            or_(
                Evidence.claim.ilike(pattern),
                Evidence.passage.ilike(pattern),
                ResearchPaper.title.ilike(pattern),
            )
        )

    count_stmt = (
        select(func.count(Evidence.id))
        .join(ResearchPaper, Evidence.paper_id == ResearchPaper.id)
        .where(*base_filters)
    )
    total = int(db.execute(count_stmt).scalar_one())

    # Breakdown by epistemic type across all user evidence matching paper scope
    breakdown_stmt = (
        select(Evidence.epistemic_type, func.count(Evidence.id))
        .join(ResearchPaper, Evidence.paper_id == ResearchPaper.id)
        .where(ResearchPaper.user_id == user_id)
        .group_by(Evidence.epistemic_type)
    )
    counts_by_type: Dict[str, int] = {
        et.value: int(cnt) for et, cnt in db.execute(breakdown_stmt).all()
    }

    rows_stmt = (
        select(Evidence, ResearchPaper, ExtractedSection)
        .join(ResearchPaper, Evidence.paper_id == ResearchPaper.id)
        .outerjoin(ExtractedSection, Evidence.section_id == ExtractedSection.id)
        .where(*base_filters)
        .order_by(Evidence.paper_id.asc(), Evidence.page_number.asc().nullslast(), Evidence.id.asc())
        .offset(offset)
        .limit(limit)
    )
    items: List[EvidenceRecordResponse] = []
    for ev, paper, sec in db.execute(rows_stmt).all():
        items.append(
            EvidenceRecordResponse(
                id=ev.id,
                paper_id=ev.paper_id,
                paper_title=paper.title or paper.original_filename,
                section_id=ev.section_id,
                section_name=sec.section_name if sec else None,
                field_name=ev.field_name,
                claim=ev.claim,
                passage=ev.passage,
                page_number=ev.page_number,
                epistemic_type=ev.epistemic_type,
                confidence=ev.confidence,
                created_at=ev.created_at,
            )
        )

    return EvidenceListResponse(
        total=total,
        offset=offset,
        limit=limit,
        counts_by_epistemic_type=counts_by_type,
        items=items,
    )


def ask_grounded_question(
    db: Session,
    user_id: int,
    question: str,
    top_k: int = 5,
) -> EvidenceAskResponse:
    """Answer a research question strictly from retrieved passages, or abstain cleanly."""
    clean_question = question.strip()
    _backend, raw_hits = semantic_search_sections(db, user_id, clean_question, top_k=top_k)
    hits = [h for h in raw_hits if h.score >= _MIN_GROUNDED_SCORE]

    if not hits:
        return EvidenceAskResponse(
            question=clean_question,
            answer=(
                "No sufficiently relevant passages were found in your uploaded papers to answer "
                "this question. NEXUS abstains rather than fabricating unsupported claims."
            ),
            grounded=False,
            mode="abstained",
            citations=[],
            epistemic_type=EpistemicType.EXTRACTED_FACT,
            limitations_note=(
                "Upload additional relevant PDFs or broaden your search keywords to locate supporting evidence."
            ),
        )

    citations = [
        EvidenceCitation(
            paper_id=h.paper_id,
            paper_title=h.paper_title,
            section_id=h.section_id,
            section_name=h.section_name,
            page_number=h.page_number,
            snippet=h.snippet,
            score=h.score,
        )
        for h in hits
    ]

    # Try grounded LLM synthesis when configured
    context_blocks = "\n\n".join(
        wrap_untrusted_document(
            c.paper_id,
            f"Title: {c.paper_title} | Section: {c.section_name} | Page: {c.page_number}\n{c.snippet}",
            max_chars=1200,
        )
        for c in citations
    )
    prompt = (
        "Answer the user question using ONLY facts explicitly present in the provided passages.\n"
        "Cite sources inline as [Paper Title, p.N]. If passages are insufficient, state that clearly.\n"
        f"Return JSON matching schema: {json.dumps(_LLMAnswerPayload.model_json_schema())}\n\n"
        f"Question: {clean_question}\n\n"
        f"Retrieved Passages:\n{context_blocks}"
    )
    llm_result = invoke_structured_llm(prompt, _LLMAnswerPayload)
    if llm_result is not None and llm_result.answer.strip():
        return EvidenceAskResponse(
            question=clean_question,
            answer=llm_result.answer.strip(),
            grounded=True,
            mode="llm_rag",
            citations=citations,
            epistemic_type=EpistemicType.AI_INTERPRETATION,
            limitations_note=(
                "Synthesized by an external LLM strictly from the cited excerpts above. "
                "Verify exact claims against the original PDF pages."
            ),
        )

    # Deterministic offline extractive fallback (zero external API keys required)
    bullet_lines = [
        f"- [{c.paper_title}, p.{c.page_number if c.page_number is not None else '?'} ({c.section_name})]: {c.snippet}"
        for c in citations[:4]
    ]
    extractive_answer = (
        f"Based on {len(citations)} relevant passage(s) retrieved from your uploaded collection:\n"
        + "\n".join(bullet_lines)
    )
    return EvidenceAskResponse(
        question=clean_question,
        answer=extractive_answer,
        grounded=True,
        mode="extractive_fallback",
        citations=citations,
        epistemic_type=EpistemicType.EXTRACTED_FACT,
        limitations_note=(
            "Generated in offline extractive mode (no external LLM configured). "
            "Passages are direct excerpts from your uploaded PDFs ranked by TF-IDF cosine similarity."
        ),
    )
