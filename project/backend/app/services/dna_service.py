"""Research DNA serialization and multi-paper DNA comparison service."""

from typing import Dict, List, Sequence, Set

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationFailureError
from app.models.enums import EpistemicType
from app.models.paper import ResearchPaper
from app.schemas.dna import (
    DNACompareFieldDiff,
    DNACompareResponse,
    EntityItemResponse,
    EvidenceItemResponse,
    PaperAnalysisResponse,
    ResearchDNAResponse,
)
from app.schemas.paper import PaperSummaryResponse
from app.services.comparison_service import ASPECT_MEANINGS, compute_paper_completeness
from app.services.extraction_service import analyze_paper_science, normalize_entity_name
from app.services.pdf_service import get_user_paper


def build_dna_response(paper: ResearchPaper) -> ResearchDNAResponse:
    """Serialize a paper's ResearchDNA together with its normalized entity tags."""
    if paper.dna is None:
        raise NotFoundError("ResearchDNA for paper", paper.id)
    dna = paper.dna
    return ResearchDNAResponse(
        id=dna.id,
        paper_id=paper.id,
        research_problem=dna.research_problem,
        research_objective=dna.research_objective,
        methodology=dna.methodology,
        algorithms=list(dna.algorithms),
        datasets=list(dna.datasets),
        experimental_setup=dna.experimental_setup,
        evaluation_metrics=list(dna.evaluation_metrics),
        results_summary=dna.results_summary,
        key_findings=list(dna.key_findings),
        limitations=list(dna.limitations),
        future_directions=list(dna.future_directions),
        missing_fields=list(dna.missing_fields),
        extraction_mode=dna.extraction_mode,
        methodologies=[EntityItemResponse.model_validate(m) for m in paper.methodologies],
        dataset_entities=[EntityItemResponse.model_validate(d) for d in paper.datasets],
        algorithm_entities=[EntityItemResponse.model_validate(a) for a in paper.algorithms],
        topics=[EntityItemResponse.model_validate(t) for t in paper.topics],
        evidence_count=len(paper.evidence_items),
        updated_at=dna.updated_at,
    )


def get_paper_dna(db: Session, user_id: int, paper_id: int) -> ResearchDNAResponse:
    """Return the Research DNA fingerprint for one user-owned paper."""
    paper = get_user_paper(db, user_id, paper_id)
    return build_dna_response(paper)


def get_paper_analysis(db: Session, user_id: int, paper_id: int) -> PaperAnalysisResponse:
    """Return full analysis combining metadata, Research DNA, and source evidence."""
    paper = get_user_paper(db, user_id, paper_id)
    if paper.dna is None:
        paper = analyze_paper_science(db, paper)
    return PaperAnalysisResponse(
        paper=PaperSummaryResponse.model_validate(paper),
        dna=build_dna_response(paper),
        evidence=[EvidenceItemResponse.model_validate(ev) for ev in paper.evidence_items],
    )


def _diff_list_field(
    field_name: str,
    papers: Sequence[ResearchPaper],
    extractor,
) -> DNACompareFieldDiff:
    values_by_paper: Dict[str, List[str] | str | None] = {}
    normalized_sets: List[Set[str]] = []
    display_lookup: Dict[str, str] = {}
    missing_ids: List[int] = []

    for paper in papers:
        items: List[str] = list(extractor(paper))
        values_by_paper[str(paper.id)] = items
        if not items:
            missing_ids.append(paper.id)
        norm_set: Set[str] = set()
        for item in items:
            norm = normalize_entity_name(item)
            norm_set.add(norm)
            display_lookup.setdefault(norm, item)
        normalized_sets.append(norm_set)

    common_norms = set.intersection(*normalized_sets) if normalized_sets else set()
    common_items = sorted(display_lookup[n] for n in common_norms)

    partial_overlaps: Dict[str, List[int]] = {}
    if len(papers) > 2:
        norm_to_pids: Dict[str, List[int]] = {}
        for paper, own_set in zip(papers, normalized_sets):
            for norm in own_set:
                norm_to_pids.setdefault(norm, []).append(paper.id)
        for norm, pids in sorted(norm_to_pids.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            if 2 <= len(pids) < len(papers):
                partial_overlaps[display_lookup[norm]] = sorted(pids)

    unique_by_paper: Dict[str, List[str]] = {}
    for paper, own_set in zip(papers, normalized_sets):
        others_union: Set[str] = set()
        for other_paper, other_set in zip(papers, normalized_sets):
            if other_paper.id != paper.id:
                others_union.update(other_set)
        unique_norms = own_set - others_union
        unique_by_paper[str(paper.id)] = sorted(display_lookup[n] for n in unique_norms)

    return DNACompareFieldDiff(
        field_name=field_name,
        field_type="list",
        meaning=ASPECT_MEANINGS.get(field_name, ""),
        values_by_paper=values_by_paper,
        common_items=common_items,
        partial_overlaps=partial_overlaps,
        unique_by_paper=unique_by_paper,
        coverage_count=len(papers) - len(missing_ids),
        missing_paper_ids=missing_ids,
    )


def _diff_text_field(
    field_name: str,
    papers: Sequence[ResearchPaper],
    extractor,
) -> DNACompareFieldDiff:
    values_by_paper: Dict[str, List[str] | str | None] = {}
    missing_ids: List[int] = []
    for paper in papers:
        val: str | None = extractor(paper)
        values_by_paper[str(paper.id)] = val
        if not val:
            missing_ids.append(paper.id)
    return DNACompareFieldDiff(
        field_name=field_name,
        field_type="text",
        meaning=ASPECT_MEANINGS.get(field_name, ""),
        values_by_paper=values_by_paper,
        common_items=[],
        unique_by_paper={},
        coverage_count=len(papers) - len(missing_ids),
        missing_paper_ids=missing_ids,
    )


def compare_paper_dna(db: Session, user_id: int, paper_ids: List[int]) -> DNACompareResponse:
    """Compare Research DNA fingerprints across 2 or more user-owned papers."""
    unique_ids = list(dict.fromkeys(paper_ids))
    if len(unique_ids) < 2:
        raise ValidationFailureError("Provide at least 2 distinct paper IDs to compare.")

    stmt = select(ResearchPaper).where(
        ResearchPaper.user_id == user_id,
        ResearchPaper.id.in_(unique_ids),
    )
    found = {p.id: p for p in db.execute(stmt).scalars().all()}
    missing = [pid for pid in unique_ids if pid not in found]
    if missing:
        raise NotFoundError("ResearchPaper", missing[0])

    ordered_papers: List[ResearchPaper] = []
    for pid in unique_ids:
        paper = found[pid]
        if paper.dna is None:
            paper = analyze_paper_science(db, paper)
        ordered_papers.append(paper)

    alg_diff = _diff_list_field("algorithms", ordered_papers, lambda p: p.dna.algorithms if p.dna else [])
    ds_diff = _diff_list_field("datasets", ordered_papers, lambda p: p.dna.datasets if p.dna else [])
    metric_diff = _diff_list_field(
        "evaluation_metrics", ordered_papers, lambda p: p.dna.evaluation_metrics if p.dna else []
    )
    method_diff = _diff_list_field(
        "methodologies", ordered_papers, lambda p: [m.name for m in p.methodologies]
    )
    topic_diff = _diff_list_field(
        "topics", ordered_papers, lambda p: [t.name for t in p.topics]
    )

    all_field_diffs = [
        _diff_text_field("research_problem", ordered_papers, lambda p: p.dna.research_problem if p.dna else None),
        _diff_text_field("research_objective", ordered_papers, lambda p: p.dna.research_objective if p.dna else None),
        _diff_text_field("methodology", ordered_papers, lambda p: p.dna.methodology if p.dna else None),
        method_diff,
        alg_diff,
        ds_diff,
        _diff_text_field("experimental_setup", ordered_papers, lambda p: p.dna.experimental_setup if p.dna else None),
        metric_diff,
        _diff_text_field("results_summary", ordered_papers, lambda p: p.dna.results_summary if p.dna else None),
        _diff_list_field("key_findings", ordered_papers, lambda p: p.dna.key_findings if p.dna else []),
        _diff_list_field("limitations", ordered_papers, lambda p: p.dna.limitations if p.dna else []),
        _diff_list_field("future_directions", ordered_papers, lambda p: p.dna.future_directions if p.dna else []),
        topic_diff,
    ]

    # Do not display completely empty/null comparison dimensions in field_diffs
    field_diffs = [d for d in all_field_diffs if d.coverage_count > 0]
    omitted_empty_fields = [d.field_name for d in all_field_diffs if d.coverage_count == 0]

    # Use the SAME canonical 12-aspect completeness formula as the Comparison Matrix
    completeness_by_paper: Dict[str, float] = {}
    for p in ordered_papers:
        score, _missing = compute_paper_completeness(p)
        completeness_by_paper[str(p.id)] = score

    return DNACompareResponse(
        papers=[PaperSummaryResponse.model_validate(p) for p in ordered_papers],
        shared_algorithms=alg_diff.common_items,
        shared_datasets=ds_diff.common_items,
        shared_metrics=metric_diff.common_items,
        shared_methodologies=method_diff.common_items,
        shared_topics=topic_diff.common_items,
        field_diffs=field_diffs,
        omitted_empty_fields=omitted_empty_fields,
        completeness_by_paper=completeness_by_paper,
        completeness_formula="Covered canonical aspects out of 12 × 100 (matches Comparison Matrix exactly).",
        epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
        note=(
            f"Showing {len(field_diffs)} valid non-empty comparison dimension(s) across the {len(ordered_papers)} "
            f"selected uploaded paper(s)"
            + (
                f" ({len(omitted_empty_fields)} empty dimension(s) omitted)."
                if omitted_empty_fields
                else "."
            )
            + " Completeness percentages use the exact canonical 12-aspect denominator."
        ),
    )
