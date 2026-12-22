"""Corpus-grounded future research hypothesis generation service.

All generated suggestions are explicitly typed as FUTURE_HYPOTHESIS with
`requires_human_validation=True` and grounded in uploaded paper evidence.
"""

import json
import logging
from typing import Dict, List

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.enums import ConfidenceLevel, EpistemicType
from app.models.intelligence import Evidence, ResearchOpportunity, ResearchSuggestion
from app.models.paper import ResearchPaper
from app.schemas.evidence import SupportingPassagePreview
from app.schemas.graph import SuggestionListResponse, SuggestionResponse
from app.services.extraction_service import analyze_paper_science
from app.services.llm_client import invoke_structured_llm
from app.services.opportunity_service import discover_corpus_opportunities

logger = logging.getLogger(__name__)

_SUGGESTION_WARNING = (
    "All suggestions are AI/heuristic future research hypotheses derived strictly from "
    "your uploaded paper collection. They require human domain validation and broader "
    "literature verification before pursuing."
)


class _LLMSuggestionDraft(BaseModel):
    title: str
    suggestion_type: str = "future_hypothesis"
    research_question: str
    rationale: str
    proposed_methods: List[str] = Field(default_factory=list)
    proposed_datasets: List[str] = Field(default_factory=list)


class _LLMSuggestionBatch(BaseModel):
    suggestions: List[_LLMSuggestionDraft] = Field(default_factory=list)


def _display_title(paper: ResearchPaper) -> str:
    return paper.title or paper.original_filename


def _serialize_suggestion(
    sug: ResearchSuggestion,
    paper_titles: Dict[int, str],
    evidence_map: Dict[int, Evidence],
) -> SuggestionResponse:
    passages: List[SupportingPassagePreview] = []
    for eid in sug.supporting_evidence_ids:
        ev = evidence_map.get(eid)
        if ev is None:
            continue
        passages.append(
            SupportingPassagePreview(
                evidence_id=ev.id,
                paper_id=ev.paper_id,
                paper_title=paper_titles.get(ev.paper_id, f"Paper {ev.paper_id}"),
                field_name=ev.field_name,
                page_number=ev.page_number,
                passage=ev.passage,
            )
        )

    return SuggestionResponse(
        id=sug.id,
        title=sug.title,
        suggestion_type=sug.suggestion_type,
        research_question=sug.research_question,
        rationale=sug.rationale,
        proposed_methods=list(sug.proposed_methods),
        proposed_datasets=list(sug.proposed_datasets),
        supporting_paper_ids=list(sug.supporting_paper_ids),
        supporting_paper_titles=[
            paper_titles.get(pid, f"Paper {pid}") for pid in sug.supporting_paper_ids
        ],
        supporting_evidence_ids=list(sug.supporting_evidence_ids),
        supporting_passages=passages,
        confidence=sug.confidence,
        requires_human_validation=sug.requires_human_validation,
        epistemic_type=sug.epistemic_type,
        created_at=sug.created_at,
    )


def _heuristic_suggestion_from_opportunity(
    user_id: int,
    opp: ResearchOpportunity,
    papers_by_id: Dict[int, ResearchPaper],
) -> ResearchSuggestion:
    """Convert one corpus-scoped opportunity into a testable research hypothesis."""
    support_papers = [papers_by_id[pid] for pid in opp.supporting_paper_ids if pid in papers_by_id]
    methods = sorted({m.name for p in support_papers for m in p.methodologies})[:4]
    datasets = sorted({ds for p in support_papers if p.dna for ds in p.dna.datasets})[:4]
    meta = opp.extra_metadata or {}

    if opp.category == "missing_combination":
        alg = str(meta.get("algorithm", "Model"))
        ds = str(meta.get("dataset", "Dataset"))
        return ResearchSuggestion(
            user_id=user_id,
            title=f"Benchmark {alg} on {ds}",
            suggestion_type="dataset_combination",
            research_question=f"How does {alg} perform on {ds} compared with existing baselines in the corpus?",
            rationale=opp.reason_for_identification,
            proposed_methods=list(dict.fromkeys([alg, *methods]))[:5],
            proposed_datasets=list(dict.fromkeys([ds, *datasets]))[:5],
            supporting_paper_ids=list(opp.supporting_paper_ids),
            supporting_evidence_ids=list(opp.supporting_evidence_ids),
            confidence=ConfidenceLevel.LOW,
            requires_human_validation=True,
            epistemic_type=EpistemicType.FUTURE_HYPOTHESIS,
        )

    if opp.category == "repeated_limitation":
        theme = str(meta.get("theme", "Shared Constraint"))
        return ResearchSuggestion(
            user_id=user_id,
            title=f"Address repeated limitation: {theme}",
            suggestion_type="limitation_mitigation",
            research_question=(
                f"Which experimental or architectural adjustments reduce the '{theme.lower()}' "
                "constraint reported across multiple uploaded papers?"
            ),
            rationale=opp.reason_for_identification,
            proposed_methods=methods or ["Controlled Experiment", "Ablation Study"],
            proposed_datasets=datasets,
            supporting_paper_ids=list(opp.supporting_paper_ids),
            supporting_evidence_ids=list(opp.supporting_evidence_ids),
            confidence=opp.confidence,
            requires_human_validation=True,
            epistemic_type=EpistemicType.FUTURE_HYPOTHESIS,
        )

    if opp.category == "converged_future_work":
        theme = str(meta.get("theme", "open direction"))
        return ResearchSuggestion(
            user_id=user_id,
            title=f"Investigate shared future direction: {theme.title()}",
            suggestion_type="future_work_synthesis",
            research_question=(
                f"How can future work on '{theme}' unify the open questions highlighted by "
                "multiple authors in this collection?"
            ),
            rationale=opp.reason_for_identification,
            proposed_methods=methods or ["Comparative Evaluation"],
            proposed_datasets=datasets,
            supporting_paper_ids=list(opp.supporting_paper_ids),
            supporting_evidence_ids=list(opp.supporting_evidence_ids),
            confidence=ConfidenceLevel.MEDIUM,
            requires_human_validation=True,
            epistemic_type=EpistemicType.FUTURE_HYPOTHESIS,
        )

    if opp.category == "dataset_diversity":
        return ResearchSuggestion(
            user_id=user_id,
            title="Cross-benchmark generalization study",
            suggestion_type="generalization_study",
            research_question=(
                "Do top-performing approaches in this collection retain their accuracy on "
                "independent out-of-distribution datasets?"
            ),
            rationale=opp.reason_for_identification,
            proposed_methods=methods or ["Controlled Experiment"],
            proposed_datasets=datasets,
            supporting_paper_ids=list(opp.supporting_paper_ids),
            supporting_evidence_ids=list(opp.supporting_evidence_ids),
            confidence=opp.confidence,
            requires_human_validation=True,
            epistemic_type=EpistemicType.FUTURE_HYPOTHESIS,
        )

    return ResearchSuggestion(
        user_id=user_id,
        title=f"Expand investigation of {opp.title}",
        suggestion_type="exploratory_study",
        research_question=(
            f"What new insights emerge when applying stronger comparative baselines to "
            f"'{opp.title.lower()}'?"
        ),
        rationale=opp.reason_for_identification,
        proposed_methods=methods,
        proposed_datasets=datasets,
        supporting_paper_ids=list(opp.supporting_paper_ids),
        supporting_evidence_ids=list(opp.supporting_evidence_ids),
        confidence=ConfidenceLevel.LOW,
        requires_human_validation=True,
        epistemic_type=EpistemicType.FUTURE_HYPOTHESIS,
    )


def generate_research_suggestions(db: Session, user_id: int) -> SuggestionListResponse:
    """Generate and persist corpus-grounded future research hypotheses."""
    papers_stmt = (
        select(ResearchPaper)
        .where(ResearchPaper.user_id == user_id)
        .order_by(ResearchPaper.id.asc())
    )
    papers = [p for p in db.execute(papers_stmt).scalars().all() if p.sections]

    for paper in papers:
        if paper.dna is None:
            analyze_paper_science(db, paper)

    db.execute(delete(ResearchSuggestion).where(ResearchSuggestion.user_id == user_id))
    db.flush()

    if not papers:
        db.commit()
        return SuggestionListResponse(
            papers_analyzed=0,
            total_suggestions=0,
            suggestions=[],
            epistemic_warning=_SUGGESTION_WARNING,
        )

    # Ensure opportunities exist to ground suggestions
    opp_stmt = (
        select(ResearchOpportunity)
        .where(ResearchOpportunity.user_id == user_id)
        .order_by(ResearchOpportunity.id.asc())
    )
    opps = list(db.execute(opp_stmt).scalars().all())
    if not opps:
        discover_corpus_opportunities(db, user_id)
        opps = list(db.execute(opp_stmt).scalars().all())

    papers_by_id = {p.id: p for p in papers}
    created: List[ResearchSuggestion] = []

    # Optional LLM synthesis grounded strictly in discovered opportunities
    if opps:
        opp_summary = [
            {
                "category": o.category,
                "title": o.title,
                "reason": o.reason_for_identification,
                "direction": o.suggested_direction,
            }
            for o in opps[:8]
        ]
        prompt = (
            "Propose up to 5 concrete, falsifiable future research hypotheses grounded strictly "
            "in the corpus observations below. Do not claim global novelty.\n"
            f"Return JSON matching schema:\n{json.dumps(_LLMSuggestionBatch.model_json_schema())}\n\n"
            f"Observations:\n{json.dumps(opp_summary, indent=2)}"
        )
        llm_batch = invoke_structured_llm(prompt, _LLMSuggestionBatch)
        if llm_batch and llm_batch.suggestions:
            all_pids = [p.id for p in papers]
            all_eids = [ev.id for p in papers for ev in p.evidence_items[:2]][:6]
            for draft in llm_batch.suggestions[:5]:
                created.append(
                    ResearchSuggestion(
                        user_id=user_id,
                        title=draft.title.strip()[:280],
                        suggestion_type=draft.suggestion_type.strip()[:90] or "future_hypothesis",
                        research_question=draft.research_question.strip(),
                        rationale=draft.rationale.strip(),
                        proposed_methods=draft.proposed_methods[:6],
                        proposed_datasets=draft.proposed_datasets[:6],
                        supporting_paper_ids=all_pids[:6],
                        supporting_evidence_ids=all_eids,
                        confidence=ConfidenceLevel.LOW,
                        requires_human_validation=True,
                        epistemic_type=EpistemicType.FUTURE_HYPOTHESIS,
                    )
                )

    if not created:
        for opp in opps[:8]:
            created.append(_heuristic_suggestion_from_opportunity(user_id, opp, papers_by_id))

    for sug in created:
        db.add(sug)
    db.commit()

    return list_user_suggestions(db, user_id)


def list_user_suggestions(db: Session, user_id: int) -> SuggestionListResponse:
    """Return persisted research suggestions enriched with titles and evidence previews."""
    papers_stmt = select(ResearchPaper).where(ResearchPaper.user_id == user_id)
    papers = list(db.execute(papers_stmt).scalars().all())
    paper_titles = {p.id: _display_title(p) for p in papers}

    ev_stmt = (
        select(Evidence)
        .join(ResearchPaper, Evidence.paper_id == ResearchPaper.id)
        .where(ResearchPaper.user_id == user_id)
    )
    evidence_map = {ev.id: ev for ev in db.execute(ev_stmt).scalars().all()}

    sug_stmt = (
        select(ResearchSuggestion)
        .where(ResearchSuggestion.user_id == user_id)
        .order_by(ResearchSuggestion.id.asc())
    )
    suggestions = list(db.execute(sug_stmt).scalars().all())

    return SuggestionListResponse(
        papers_analyzed=len([p for p in papers if p.sections]),
        total_suggestions=len(suggestions),
        suggestions=[_serialize_suggestion(s, paper_titles, evidence_map) for s in suggestions],
        epistemic_warning=_SUGGESTION_WARNING,
    )
