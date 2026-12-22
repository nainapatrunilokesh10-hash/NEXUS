"""Corpus-scoped underrepresented research opportunity discovery engine.

All outputs are strictly framed as potential opportunities within the user's uploaded
collection — never as proven global gaps in all published literature.
"""

from collections import defaultdict
import re
from typing import Dict, List, Sequence, Set, Tuple

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.enums import ConfidenceLevel, EpistemicType
from app.models.intelligence import Evidence, ResearchOpportunity
from app.models.paper import ResearchPaper
from app.schemas.evidence import (
    OpportunityDiscoveryResponse,
    OpportunityResponse,
    SupportingPassagePreview,
)
from app.services.comparison_service import _detect_repeated_limitations
from app.services.extraction_service import analyze_paper_science

_FUTURE_STOPWORDS = {
    "future", "work", "should", "would", "could", "explore", "evaluate", "investigate",
    "research", "directions", "direction", "further", "study", "studies", "paper",
    "model", "models", "approach", "methods", "method", "using", "across", "their",
    "extend", "this", "that", "with", "from", "into", "more", "than", "also",
}

_CORPUS_WARNING = (
    "These are potentially underrepresented areas detected strictly within your uploaded "
    "paper collection. They are NOT proven global research gaps without broader external "
    "literature review."
)


def _display_title(paper: ResearchPaper) -> str:
    return paper.title or paper.original_filename


def _evidence_ids_for_papers(
    papers: Sequence[ResearchPaper],
    target_ids: Set[int],
    field_filter: Set[str] | None = None,
    limit: int = 6,
) -> List[int]:
    collected: List[int] = []
    for paper in papers:
        if paper.id not in target_ids:
            continue
        for ev in paper.evidence_items:
            if field_filter and ev.field_name not in field_filter:
                continue
            collected.append(ev.id)
            if len(collected) >= limit:
                return collected
    return collected


def _serialize_opportunity(
    opp: ResearchOpportunity,
    paper_titles: Dict[int, str],
    evidence_map: Dict[int, Evidence],
) -> OpportunityResponse:
    passages: List[SupportingPassagePreview] = []
    for eid in opp.supporting_evidence_ids:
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

    return OpportunityResponse(
        id=opp.id,
        title=opp.title,
        category=opp.category,
        reason_for_identification=opp.reason_for_identification,
        supporting_paper_ids=list(opp.supporting_paper_ids),
        supporting_paper_titles=[
            paper_titles.get(pid, f"Paper {pid}") for pid in opp.supporting_paper_ids
        ],
        supporting_evidence_ids=list(opp.supporting_evidence_ids),
        supporting_passages=passages,
        relevant_limitations=list(opp.relevant_limitations),
        suggested_direction=opp.suggested_direction,
        confidence=opp.confidence,
        analysis_limitations=opp.analysis_limitations,
        epistemic_type=opp.epistemic_type,
        extra_metadata=dict(opp.extra_metadata),
        created_at=opp.created_at,
    )


def discover_corpus_opportunities(db: Session, user_id: int) -> OpportunityDiscoveryResponse:
    """Identify and persist potentially underrepresented areas across the user's papers."""
    stmt = (
        select(ResearchPaper)
        .where(ResearchPaper.user_id == user_id)
        .order_by(ResearchPaper.id.asc())
    )
    papers = [p for p in db.execute(stmt).scalars().all() if p.sections]

    # Ensure every paper with sections has Research DNA and evidence mapped
    for paper in papers:
        if paper.dna is None:
            analyze_paper_science(db, paper)

    # Clear prior opportunities for idempotent re-discovery
    db.execute(delete(ResearchOpportunity).where(ResearchOpportunity.user_id == user_id))
    db.flush()

    n = len(papers)
    if n == 0:
        db.commit()
        return OpportunityDiscoveryResponse(
            papers_analyzed=0,
            total_opportunities=0,
            opportunities=[],
            corpus_scope_warning=_CORPUS_WARNING,
        )

    base_limitation = (
        f"Analysis covers only {n} uploaded paper(s) using local extraction metadata; "
        "coverage may reflect upload selection bias rather than the wider scientific field."
    )
    created: List[ResearchOpportunity] = []

    # 1. Underrepresented Topics
    topic_papers: Dict[str, Set[int]] = defaultdict(set)
    for p in papers:
        for t in p.topics:
            topic_papers[t.name].add(p.id)
    if n >= 2:
        for topic_name, pids in sorted(topic_papers.items(), key=lambda kv: (len(kv[1]), kv[0])):
            if len(pids) == 1 and len(topic_papers) >= 2:
                ev_ids = _evidence_ids_for_papers(papers, pids, {"abstract", "research_objective", "research_problem"})
                created.append(
                    ResearchOpportunity(
                        user_id=user_id,
                        title=f"Underrepresented topic in collection: {topic_name}",
                        category="underrepresented_topic",
                        reason_for_identification=(
                            f"'{topic_name}' appears in only 1 of {n} uploaded paper(s) "
                            f"({round(100 / n, 1)}% of the collection), receiving less attention than dominant themes."
                        ),
                        supporting_paper_ids=sorted(pids),
                        supporting_evidence_ids=ev_ids,
                        relevant_limitations=[
                            lim for p in papers if p.id in pids and p.dna for lim in p.dna.limitations[:2]
                        ],
                        suggested_direction=(
                            f"Investigate whether methods from the rest of your collection can enrich "
                            f"'{topic_name}' studies or add comparative evaluations."
                        ),
                        confidence=ConfidenceLevel.LOW if n < 4 else ConfidenceLevel.MEDIUM,
                        analysis_limitations=base_limitation,
                        epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
                        extra_metadata={"topic": topic_name, "paper_count": len(pids), "corpus_size": n},
                    )
                )
                if len([o for o in created if o.category == "underrepresented_topic"]) >= 4:
                    break

    # 2. Rarely Used Methodologies
    method_papers: Dict[str, Set[int]] = defaultdict(set)
    for p in papers:
        for m in p.methodologies:
            method_papers[m.name].add(p.id)
    if len(method_papers) >= 2 and n >= 2:
        for method_name, pids in sorted(method_papers.items(), key=lambda kv: (len(kv[1]), kv[0])):
            if len(pids) == 1:
                ev_ids = _evidence_ids_for_papers(papers, pids, {"methodology", "experimental_setup"})
                created.append(
                    ResearchOpportunity(
                        user_id=user_id,
                        title=f"Rarely used methodology in collection: {method_name}",
                        category="underrepresented_methodology",
                        reason_for_identification=(
                            f"'{method_name}' is used in only 1 of {n} uploaded paper(s) "
                            "compared with other methodologies present in the corpus."
                        ),
                        supporting_paper_ids=sorted(pids),
                        supporting_evidence_ids=ev_ids,
                        relevant_limitations=[
                            lim for p in papers if p.id in pids and p.dna for lim in p.dna.limitations[:2]
                        ],
                        suggested_direction=(
                            f"Evaluate '{method_name}' against baselines or datasets used in the other "
                            "uploaded papers to test whether it generalizes."
                        ),
                        confidence=ConfidenceLevel.LOW,
                        analysis_limitations=base_limitation,
                        epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
                        extra_metadata={"methodology": method_name, "paper_count": len(pids), "corpus_size": n},
                    )
                )
                if len([o for o in created if o.category == "underrepresented_methodology"]) >= 3:
                    break

    # 3. Limited Dataset Diversity
    dataset_papers: Dict[str, Set[int]] = defaultdict(set)
    for p in papers:
        ds_names = set(p.dna.datasets) if p.dna else {d.name for d in p.datasets}
        for ds in ds_names:
            dataset_papers[ds].add(p.id)
    if dataset_papers and len(dataset_papers) <= 2 and n >= 2:
        all_pids = {p.id for p in papers}
        ev_ids = _evidence_ids_for_papers(papers, all_pids, {"dataset", "experimental_setup"})
        created.append(
            ResearchOpportunity(
                user_id=user_id,
                title="Limited dataset diversity across uploaded papers",
                category="dataset_diversity",
                reason_for_identification=(
                    f"Only {len(dataset_papers)} unique dataset(s) ({', '.join(sorted(dataset_papers))}) "
                    f"were detected across {n} uploaded paper(s), increasing benchmark overfitting risk."
                ),
                supporting_paper_ids=sorted(all_pids),
                supporting_evidence_ids=ev_ids,
                relevant_limitations=[
                    lim for p in papers if p.dna for lim in p.dna.limitations[:1]
                ][:4],
                suggested_direction=(
                    "Assess top-performing models on additional independent, geographically or "
                    "demographically diverse benchmarks beyond the current collection."
                ),
                confidence=ConfidenceLevel.MEDIUM if n >= 3 else ConfidenceLevel.LOW,
                analysis_limitations=base_limitation,
                epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
                extra_metadata={"datasets": sorted(dataset_papers), "corpus_size": n},
            )
        )

    # 4. Unexplored Algorithm x Dataset Combinations (present separately, never paired)
    alg_papers: Dict[str, Set[int]] = defaultdict(set)
    observed_pairs: Set[Tuple[str, str]] = set()
    for p in papers:
        algs = set(p.dna.algorithms) if p.dna else {a.name for a in p.algorithms}
        ds_names = set(p.dna.datasets) if p.dna else {d.name for d in p.datasets}
        for alg in algs:
            alg_papers[alg].add(p.id)
            for ds in ds_names:
                observed_pairs.add((alg, ds))

    if len(alg_papers) >= 2 and len(dataset_papers) >= 2:
        combo_count = 0
        for alg in sorted(alg_papers):
            for ds in sorted(dataset_papers):
                if (alg, ds) in observed_pairs:
                    continue
                support_pids = alg_papers[alg] | dataset_papers[ds]
                ev_ids = _evidence_ids_for_papers(papers, support_pids, {"algorithm", "dataset"})
                created.append(
                    ResearchOpportunity(
                        user_id=user_id,
                        title=f"Unpaired combination in collection: {alg} × {ds}",
                        category="missing_combination",
                        reason_for_identification=(
                            f"'{alg}' and '{ds}' both appear in your uploaded collection, "
                            "but zero uploaded papers evaluate this combination together."
                        ),
                        supporting_paper_ids=sorted(support_pids),
                        supporting_evidence_ids=ev_ids,
                        relevant_limitations=[
                            lim for p in papers if p.id in support_pids and p.dna for lim in p.dna.limitations[:1]
                        ][:3],
                        suggested_direction=(
                            f"Design a controlled experiment evaluating {alg} on {ds} and compare "
                            "results against the existing baselines reported in the supporting papers."
                        ),
                        confidence=ConfidenceLevel.LOW,
                        analysis_limitations=(
                            base_limitation + " Combination absence only reflects the uploaded PDFs; "
                            "external papers may already have tested it."
                        ),
                        epistemic_type=EpistemicType.AI_INTERPRETATION,
                        extra_metadata={"algorithm": alg, "dataset": ds},
                    )
                )
                combo_count += 1
                if combo_count >= 4:
                    break
            if combo_count >= 4:
                break

    # 5. Repeated Limitations Across Multiple Papers
    for rep in _detect_repeated_limitations(papers)[:3]:
        pid_set = set(rep.paper_ids)
        ev_ids = _evidence_ids_for_papers(papers, pid_set, {"limitation"})
        created.append(
            ResearchOpportunity(
                user_id=user_id,
                title=f"Repeated limitation theme: {rep.theme}",
                category="repeated_limitation",
                reason_for_identification=(
                    f"Limitation statements referencing '{rep.theme.lower()}' appear across "
                    f"{rep.count} of {n} uploaded paper(s)."
                ),
                supporting_paper_ids=rep.paper_ids,
                supporting_evidence_ids=ev_ids,
                relevant_limitations=rep.sample_statements,
                suggested_direction=(
                    f"Target the shared '{rep.theme.lower()}' constraint directly through targeted "
                    "data collection, regularization, or revised evaluation protocols."
                ),
                confidence=ConfidenceLevel.MEDIUM if rep.count >= 3 else ConfidenceLevel.LOW,
                analysis_limitations=base_limitation,
                epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
                extra_metadata={"theme": rep.theme, "paper_count": rep.count},
            )
        )

    # 6. Converged Future Directions Mentioned by Multiple Authors
    fw_tokens: Dict[str, List[Tuple[int, str]]] = defaultdict(list)
    for p in papers:
        if not p.dna:
            continue
        for direction in p.dna.future_directions:
            for tok in re.findall(r"[a-z]{5,}", direction.lower()):
                if tok not in _FUTURE_STOPWORDS:
                    fw_tokens[tok].append((p.id, direction))

    added_fw_sets: Set[Tuple[int, ...]] = set()
    fw_count = 0
    for tok, entries in sorted(fw_tokens.items(), key=lambda kv: (-len({p for p, _ in kv[1]}), kv[0])):
        pids = sorted({p for p, _ in entries})
        if len(pids) < 2:
            continue
        key = tuple(pids)
        if key in added_fw_sets:
            continue
        added_fw_sets.add(key)
        sample_dirs = list(dict.fromkeys(d for _, d in entries))[:3]
        ev_ids = _evidence_ids_for_papers(papers, set(pids), {"future_direction"})
        created.append(
            ResearchOpportunity(
                user_id=user_id,
                title=f"Shared author future direction: {tok.title()}",
                category="converged_future_work",
                reason_for_identification=(
                    f"{len(pids)} uploaded paper(s) independently highlight future work involving '{tok}'."
                ),
                supporting_paper_ids=pids,
                supporting_evidence_ids=ev_ids,
                relevant_limitations=sample_dirs,
                suggested_direction=(
                    f"Prioritize an investigation addressing '{tok}' as explicitly motivated by multiple "
                    "authors inside this collection."
                ),
                confidence=ConfidenceLevel.MEDIUM,
                analysis_limitations=base_limitation,
                epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
                extra_metadata={"theme": tok, "sample_directions": sample_dirs},
            )
        )
        fw_count += 1
        if fw_count >= 3:
            break

    # Fallback signal when corpus has 1 paper or zero cross-paper triggers yet
    if not created:
        first_paper = papers[0]
        all_ids = [p.id for p in papers]
        ev_ids = _evidence_ids_for_papers(papers, set(all_ids), None, limit=4)
        created.append(
            ResearchOpportunity(
                user_id=user_id,
                title="Expand collection to uncover stronger cross-paper patterns",
                category="corpus_coverage",
                reason_for_identification=(
                    f"Only {n} paper(s) with limited overlapping entities are currently uploaded, "
                    "limiting reliable cross-paper gap signals."
                ),
                supporting_paper_ids=all_ids,
                supporting_evidence_ids=ev_ids,
                relevant_limitations=list(first_paper.dna.limitations[:2]) if first_paper.dna else [],
                suggested_direction=(
                    "Upload at least 3–5 related papers covering competing methods and datasets "
                    "to surface higher-confidence underrepresented combinations."
                ),
                confidence=ConfidenceLevel.LOW,
                analysis_limitations=base_limitation,
                epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
                extra_metadata={"corpus_size": n},
            )
        )

    for opp in created:
        db.add(opp)
    db.commit()

    return list_user_opportunities(db, user_id)


def list_user_opportunities(db: Session, user_id: int) -> OpportunityDiscoveryResponse:
    """Return persisted corpus-scoped opportunities enriched with titles and evidence previews."""
    papers_stmt = select(ResearchPaper).where(ResearchPaper.user_id == user_id)
    papers = list(db.execute(papers_stmt).scalars().all())
    paper_titles = {p.id: _display_title(p) for p in papers}

    ev_stmt = (
        select(Evidence)
        .join(ResearchPaper, Evidence.paper_id == ResearchPaper.id)
        .where(ResearchPaper.user_id == user_id)
    )
    evidence_map = {ev.id: ev for ev in db.execute(ev_stmt).scalars().all()}

    opp_stmt = (
        select(ResearchOpportunity)
        .where(ResearchOpportunity.user_id == user_id)
        .order_by(ResearchOpportunity.id.asc())
    )
    opps = list(db.execute(opp_stmt).scalars().all())

    return OpportunityDiscoveryResponse(
        papers_analyzed=len([p for p in papers if p.sections]),
        total_opportunities=len(opps),
        opportunities=[_serialize_opportunity(o, paper_titles, evidence_map) for o in opps],
        corpus_scope_warning=_CORPUS_WARNING,
    )
