"""Cross-paper comparison matrix, frequency statistics, repeated limitations, and conflict signals."""

from collections import defaultdict
import re
from typing import Callable, Dict, List, Sequence, Set, Tuple

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.enums import ConfidenceLevel, EpistemicType, RelationshipType
from app.models.intelligence import PaperRelationship
from app.models.paper import ResearchPaper
from app.schemas.comparison import (
    AspectCoverageItem,
    ComparisonMatrixRow,
    ConflictCandidate,
    CrossPaperComparisonResponse,
    EntityFrequencyItem,
    RepeatedLimitationItem,
    SimilarityMatrixResponse,
)
from app.services.embedding_service import (
    build_similarity_pairs,
    build_topic_clusters,
    compute_and_store_embeddings,
)
from app.services.extraction_service import analyze_paper_science

_LIMITATION_STOPWORDS = {
    "evaluation", "limited", "limitations", "model", "models", "paper", "study",
    "results", "using", "across", "their", "these", "which", "would", "could",
    "based", "approach", "method", "methods", "however", "although", "dataset",
    "datasets", "training", "testing", "only", "more", "less", "than", "with",
}

_POSITIVE_POLARITY_RE = re.compile(
    r"\b(?:outperform(?:s|ed)?|improv(?:e|es|ed)|superior|higher accuracy|lower error|"
    r"lower rmse|better|effective|robust|reduces error|reduced error|"
    r"achieves state-of-the-art)\b",
    re.IGNORECASE,
)
_NEGATIVE_POLARITY_RE = re.compile(
    r"\b(?:underperform(?:s|ed)?|worse|fails?|fail to|degrades?|lower accuracy|"
    r"higher error|higher rmse|ineffective|struggles?|brittle|no improvement|"
    r"does not improve|unable to|not outperform)\b",
    re.IGNORECASE,
)


def _display_title(paper: ResearchPaper) -> str:
    return paper.title or paper.original_filename


def _compute_entity_frequency(
    papers: Sequence[ResearchPaper],
    extractor: Callable[[ResearchPaper], Sequence[str]],
) -> List[EntityFrequencyItem]:
    total = len(papers)
    if total == 0:
        return []
    bucket: Dict[str, Set[int]] = defaultdict(set)
    display: Dict[str, str] = {}

    for paper in papers:
        for raw in extractor(paper):
            norm = raw.strip().lower()
            if not norm:
                continue
            bucket[norm].add(paper.id)
            display.setdefault(norm, raw.strip())

    items = [
        EntityFrequencyItem(
            name=display[norm],
            count=len(pids),
            percentage=round((len(pids) / total) * 100.0, 1),
            paper_ids=sorted(pids),
        )
        for norm, pids in bucket.items()
    ]
    items.sort(key=lambda it: (-it.count, it.name.lower()))
    return items


def _keywords(text: str) -> Set[str]:
    tokens = re.findall(r"[a-z]{4,}", text.lower())
    return {t for t in tokens if t not in _LIMITATION_STOPWORDS}


def _detect_repeated_limitations(papers: Sequence[ResearchPaper]) -> List[RepeatedLimitationItem]:
    """Group limitation statements across distinct papers sharing substantive keywords."""
    token_to_entries: Dict[str, List[Tuple[int, str]]] = defaultdict(list)
    for paper in papers:
        if not paper.dna:
            continue
        for statement in paper.dna.limitations:
            for tok in _keywords(statement):
                token_to_entries[tok].append((paper.id, statement))

    candidates: List[RepeatedLimitationItem] = []
    seen_paper_sets: Set[Tuple[int, ...]] = set()
    for tok, entries in sorted(token_to_entries.items(), key=lambda kv: (-len({p for p, _ in kv[1]}), kv[0])):
        unique_papers = sorted({p for p, _ in entries})
        if len(unique_papers) < 2:
            continue
        key = tuple(unique_papers)
        if key in seen_paper_sets and len(candidates) >= 8:
            continue
        seen_paper_sets.add(key)
        sample_statements = list(dict.fromkeys(stmt for _, stmt in entries))[:4]
        candidates.append(
            RepeatedLimitationItem(
                theme=tok.title(),
                count=len(unique_papers),
                paper_ids=unique_papers,
                sample_statements=sample_statements,
                epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
            )
        )
        if len(candidates) >= 12:
            break
    return candidates


_NEGATED_NEGATIVE_RE = re.compile(
    r"\b(?:does not|did not|do not|no|not|without)\s+(?:significantly\s+)?(?:degrade|fail|underperform|worsen|worse)\b",
    re.IGNORECASE,
)
_NEGATED_POSITIVE_RE = re.compile(
    r"\b(?:does not|did not|do not|no|not|fails?\s+to|unable\s+to)\s+(?:significantly\s+)?(?:outperform|improve|better|superior)\b",
    re.IGNORECASE,
)

_ASPECT_DEFINITIONS: Sequence[Tuple[str, str]] = (
    ("research_problem", "Research Problem"),
    ("research_objective", "Research Objective"),
    ("methodology", "Methodology"),
    ("algorithms", "Algorithms & Models"),
    ("datasets", "Datasets & Benchmarks"),
    ("experimental_setup", "Experimental Setup"),
    ("evaluation_metrics", "Evaluation Metrics"),
    ("results_summary", "Results Summary"),
    ("key_findings", "Key Findings"),
    ("limitations", "Limitations"),
    ("future_directions", "Future Directions"),
    ("topics", "Research Topics"),
)

ASPECT_MEANINGS: Dict[str, str] = {
    "research_problem": "Defines the core scientific issue or bottleneck each study addresses; comparing it shows whether the papers solve the same problem.",
    "research_objective": "Captures the stated goal or hypothesis of the study; comparing it clarifies alignment in research intent.",
    "methodology": "Describes the overarching research design or modeling strategy; comparing it highlights differences in experimental approach.",
    "methodologies": "Lists canonical research methodologies detected across papers; comparing them shows shared versus unique study designs.",
    "algorithms": "Lists specific models, architectures, or algorithms used; comparing them reveals technical overlap and architectural novelty.",
    "datasets": "Lists datasets or benchmarks evaluated on; comparing them indicates whether performance metrics are directly comparable.",
    "experimental_setup": "Summarizes training, validation, and baseline configuration; comparing it reveals fairness and reproducibility differences.",
    "evaluation_metrics": "Lists quantitative metrics used to measure performance; comparing them shows whether results use the same evaluation yardstick.",
    "results_summary": "Condenses primary experimental outcomes; comparing it contrasts overall effectiveness across studies.",
    "key_findings": "Enumerates core takeaways reported by authors; comparing them surfaces reinforcing evidence or divergent claims.",
    "limitations": "Documents constraints, assumptions, and weaknesses; comparing them exposes recurring field-wide gaps.",
    "future_directions": "Identifies open questions proposed by authors; comparing them guides follow-up research priorities.",
    "topics": "Classifies high-level research domains; comparing them verifies thematic relevance across papers.",
}


def _polarity(text: str) -> int:
    """Return +1 (positive), -1 (negative), or 0 (neutral/mixed) with negation awareness."""
    # Check negated phrases first so "does not degrade" isn't misread as negative
    if _NEGATED_POSITIVE_RE.search(text):
        return -1
    if _NEGATED_NEGATIVE_RE.search(text):
        cleaned = _NEGATED_NEGATIVE_RE.sub("", text)
        pos = bool(_POSITIVE_POLARITY_RE.search(cleaned))
        neg = bool(_NEGATIVE_POLARITY_RE.search(cleaned))
        if neg and not pos:
            return -1
        return 1 if pos else 0
    pos = bool(_POSITIVE_POLARITY_RE.search(text))
    neg = bool(_NEGATIVE_POLARITY_RE.search(text))
    if pos and not neg:
        return 1
    if neg and not pos:
        return -1
    return 0


def _paper_aspect_presence(paper: ResearchPaper) -> Dict[str, bool]:
    """Check presence of all 12 core research aspects for completeness auditing."""
    dna = paper.dna
    return {
        "research_problem": bool(dna and dna.research_problem),
        "research_objective": bool(dna and dna.research_objective),
        "methodology": bool((dna and dna.methodology) or paper.methodologies),
        "algorithms": bool((dna and dna.algorithms) or paper.algorithms),
        "datasets": bool((dna and dna.datasets) or paper.datasets),
        "experimental_setup": bool(dna and dna.experimental_setup),
        "evaluation_metrics": bool(dna and dna.evaluation_metrics),
        "results_summary": bool(dna and dna.results_summary),
        "key_findings": bool(dna and dna.key_findings),
        "limitations": bool(dna and dna.limitations),
        "future_directions": bool(dna and dna.future_directions),
        "topics": bool(paper.topics),
    }


def compute_paper_completeness(paper: ResearchPaper) -> Tuple[float, List[str]]:
    """Return (completeness_pct, missing_aspect_keys) across all 12 research aspects."""
    presence = _paper_aspect_presence(paper)
    missing = [key for key, _label in _ASPECT_DEFINITIONS if not presence.get(key, False)]
    total = len(_ASPECT_DEFINITIONS)
    covered = total - len(missing)
    return round((covered / total) * 100.0, 1), missing


def _build_aspect_coverage(papers: Sequence[ResearchPaper]) -> List[AspectCoverageItem]:
    """Build corpus-wide aspect coverage report across all 12 core dimensions."""
    total = len(papers)
    if total == 0:
        return []
    presence_by_paper = [(p.id, _paper_aspect_presence(p)) for p in papers]
    items: List[AspectCoverageItem] = []
    for key, label in _ASPECT_DEFINITIONS:
        missing_ids = [pid for pid, pres in presence_by_paper if not pres.get(key, False)]
        covered = total - len(missing_ids)
        items.append(
            AspectCoverageItem(
                aspect=key,
                label=label,
                covered_count=covered,
                total_papers=total,
                coverage_pct=round((covered / total) * 100.0, 1),
                meaning=ASPECT_MEANINGS.get(key, ""),
                missing_paper_ids=missing_ids,
            )
        )
    return items


def _detect_conflict_candidates(
    db: Session,
    papers: Sequence[ResearchPaper],
) -> List[ConflictCandidate]:
    """Surface potential conflicting claims when papers share context with opposing polarity.

    All results are explicitly typed as AI_INTERPRETATION candidates requiring human review.
    """
    scoped_ids = [p.id for p in papers]
    if scoped_ids:
        db.execute(
            delete(PaperRelationship).where(
                PaperRelationship.source_paper_id.in_(scoped_ids),
                PaperRelationship.target_paper_id.in_(scoped_ids),
                PaperRelationship.relationship_type == RelationshipType.CONTRADICTS,
            )
        )
        db.flush()

    conflicts: List[ConflictCandidate] = []
    for i in range(len(papers)):
        for j in range(i + 1, len(papers)):
            p_a, p_b = papers[i], papers[j]
            if not p_a.dna or not p_b.dna:
                continue

            shared_algs = {a.lower() for a in p_a.dna.algorithms} & {a.lower() for a in p_b.dna.algorithms}
            shared_ds = {d.lower() for d in p_a.dna.datasets} & {d.lower() for d in p_b.dna.datasets}
            shared_metrics = {m.lower() for m in p_a.dna.evaluation_metrics} & {
                m.lower() for m in p_b.dna.evaluation_metrics
            }
            # Require at least one shared algorithm OR shared dataset (never flag on generic metric name alone)
            if not (shared_algs or shared_ds):
                continue
            shared_context = sorted(shared_algs | shared_ds | shared_metrics)

            claims_a = list(p_a.dna.key_findings) + list(p_a.dna.limitations)
            claims_b = list(p_b.dna.key_findings) + list(p_b.dna.limitations)

            matched = False
            for c_a in claims_a:
                pol_a = _polarity(c_a)
                if pol_a == 0:
                    continue
                for c_b in claims_b:
                    pol_b = _polarity(c_b)
                    if pol_b == 0 or pol_a == pol_b:
                        continue
                    context_label = ", ".join(s.title() for s in shared_context[:3])
                    rationale = (
                        f"Both papers reference {context_label}, but one statement uses positive "
                        "performance language while the other uses negative/limiting language. "
                        "Requires human review to verify whether conditions actually conflict."
                    )
                    conflicts.append(
                        ConflictCandidate(
                            shared_context=context_label,
                            paper_a_id=p_a.id,
                            paper_a_title=_display_title(p_a),
                            paper_a_claim=c_a,
                            paper_b_id=p_b.id,
                            paper_b_title=_display_title(p_b),
                            paper_b_claim=c_b,
                            rationale=rationale,
                            confidence=ConfidenceLevel.LOW,
                            epistemic_type=EpistemicType.AI_INTERPRETATION,
                        )
                    )
                    db.add(
                        PaperRelationship(
                            source_paper_id=p_a.id,
                            target_paper_id=p_b.id,
                            relationship_type=RelationshipType.CONTRADICTS,
                            score=0.5,
                            rationale=rationale,
                            shared_entities=shared_context[:6],
                            epistemic_type=EpistemicType.AI_INTERPRETATION,
                        )
                    )
                    matched = True
                    break
                if matched:
                    break

    db.commit()
    return conflicts[:15]


def build_cross_paper_comparison(
    db: Session,
    user_id: int,
    paper_ids: Sequence[int] | None = None,
) -> CrossPaperComparisonResponse:
    """Build complete cross-paper matrix, frequencies, clusters, similarity, and conflicts."""
    # Ensure every included paper has Research DNA built BEFORE computing embeddings
    pre_stmt = select(ResearchPaper).where(ResearchPaper.user_id == user_id).order_by(ResearchPaper.id.asc())
    if paper_ids:
        pre_stmt = pre_stmt.where(ResearchPaper.id.in_(list(paper_ids)))
    for paper in db.execute(pre_stmt).scalars().all():
        if paper.dna is None and paper.sections:
            analyze_paper_science(db, paper)

    run_info, papers, vectors, sim_matrix, vocab = compute_and_store_embeddings(db, user_id, paper_ids)

    matrix_rows = []
    for p in papers:
        completeness_score, missing_fields = compute_paper_completeness(p)
        matrix_rows.append(
            ComparisonMatrixRow(
                paper_id=p.id,
                title=_display_title(p),
                publication_year=p.publication_year,
                extraction_mode=p.extraction_mode,
                methodologies=[m.name for m in p.methodologies],
                algorithms=list(p.dna.algorithms) if p.dna else [a.name for a in p.algorithms],
                datasets=list(p.dna.datasets) if p.dna else [d.name for d in p.datasets],
                evaluation_metrics=list(p.dna.evaluation_metrics) if p.dna else [],
                topics=[t.name for t in p.topics],
                research_problem=p.dna.research_problem if p.dna else None,
                research_objective=p.dna.research_objective if p.dna else None,
                methodology=p.dna.methodology if p.dna else None,
                experimental_setup=p.dna.experimental_setup if p.dna else None,
                results_summary=p.dna.results_summary if p.dna else None,
                key_findings=list(p.dna.key_findings) if p.dna else [],
                limitations=list(p.dna.limitations) if p.dna else [],
                future_directions=list(p.dna.future_directions) if p.dna else [],
                missing_fields=missing_fields,
                completeness_score=completeness_score,
            )
        )

    backend = run_info.backend
    clusters = build_topic_clusters(papers, vectors, vocab)
    top_pairs = build_similarity_pairs(papers, sim_matrix)

    similarity_response = SimilarityMatrixResponse(
        paper_ids=[p.id for p in papers],
        paper_titles=[_display_title(p) for p in papers],
        matrix=[[round(float(val), 4) for val in row] for row in sim_matrix.tolist()] if sim_matrix.size else [],
        top_pairs=top_pairs,
        clusters=clusters,
        embedding_backend=backend,
        epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
    )

    repeated_limitations = _detect_repeated_limitations(papers)
    conflict_candidates = _detect_conflict_candidates(db, papers)
    aspect_coverage = _build_aspect_coverage(papers)

    return CrossPaperComparisonResponse(
        papers_analyzed=len(papers),
        embedding_backend=backend,
        matrix_rows=matrix_rows,
        methodology_frequency=_compute_entity_frequency(papers, lambda p: [m.name for m in p.methodologies]),
        dataset_frequency=_compute_entity_frequency(
            papers, lambda p: p.dna.datasets if p.dna else [d.name for d in p.datasets]
        ),
        algorithm_frequency=_compute_entity_frequency(
            papers, lambda p: p.dna.algorithms if p.dna else [a.name for a in p.algorithms]
        ),
        metric_frequency=_compute_entity_frequency(
            papers, lambda p: p.dna.evaluation_metrics if p.dna else []
        ),
        topic_frequency=_compute_entity_frequency(papers, lambda p: [t.name for t in p.topics]),
        repeated_limitations=repeated_limitations,
        conflict_candidates=conflict_candidates,
        aspect_coverage=aspect_coverage,
        similarity_matrix=similarity_response,
        epistemic_note=(
            f"All counts, similarity scores, aspect coverage metrics, and patterns are computed strictly across your "
            f"{len(papers)} uploaded paper(s). Conflict candidates are negation-aware AI interpretations "
            "requiring human verification."
        ),
    )
