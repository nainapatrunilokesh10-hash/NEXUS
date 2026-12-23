"""Automatic cross-paper comparison and latest-paper discovery (<= 2 months).

Integrates:
- SciSpace API (primary external scholarly search when SCISPACE_API_KEY is set)
- OpenAlex & arXiv public APIs (optional transparent fallback when SciSpace is unavailable)
- Google Gemini API (structured aspect-by-aspect comparative synthesis when GEMINI_API_KEY is set)
- Deterministic local heuristic fallback so all endpoints stay reliable offline or without keys.

Strictly enforces a maximum recency window of 60 days (2 months) for latest-paper comparisons.
"""

from datetime import date, datetime, timedelta, timezone
import json
import logging
import re
from typing import Any, Dict, List, Sequence, Tuple
import xml.etree.ElementTree as ET

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.enums import EpistemicType
from app.models.paper import ResearchPaper
from app.schemas.comparison import (
    AspectComparisonRow,
    AutoCompareResponse,
    ExternalPaperCandidate,
    IntegrationStatusResponse,
    LatestPapersCompareResponse,
)
from app.services.comparison_service import (
    ASPECT_MEANINGS,
    build_cross_paper_comparison,
    compute_paper_completeness,
)
from app.services.extraction_service import (
    _ALGORITHM_LEXICON,
    _DATASET_LEXICON,
    _FINDING_CUES,
    _LIMITATION_CUES,
    _METHODOLOGY_LEXICON,
    _METRIC_LEXICON,
    _match_lexicon,
    _split_sentences,
    analyze_paper_science,
)
from app.services.llm_client import invoke_structured_gemini, wrap_untrusted_document
from app.services.pdf_service import get_user_paper

logger = logging.getLogger(__name__)

MAX_ALLOWED_RECENT_DAYS = 60  # Hard cap: maximum 2 months


class _GeminiAutoCompareSynthesis(BaseModel):
    overall_summary: str
    aspect_comparisons: List[AspectComparisonRow] = Field(default_factory=list)
    shared_strengths: List[str] = Field(default_factory=list)
    key_differences: List[str] = Field(default_factory=list)


class _GeminiLatestSynthesis(BaseModel):
    overall_summary: str
    novelty_assessment: str
    aspect_comparisons: List[AspectComparisonRow] = Field(default_factory=list)
    advancements_in_latest: List[str] = Field(default_factory=list)
    recommended_followups: List[str] = Field(default_factory=list)


def get_integration_status() -> IntegrationStatusResponse:
    """Return non-secret status for Gemini, SciSpace, auto-compare, and recency cap."""
    settings = get_settings()
    return IntegrationStatusResponse(
        gemini_configured=settings.gemini_configured,
        gemini_model=settings.GEMINI_MODEL or settings.LLM_MODEL or "gemini-2.0-flash",
        scispace_configured=settings.scispace_configured,
        external_fallback_enabled=settings.ENABLE_EXTERNAL_FALLBACK_APIS,
        auto_compare_on_upload=settings.AUTO_COMPARE_ON_UPLOAD,
        max_recent_window_days=min(settings.RECENT_PAPERS_WINDOW_DAYS, MAX_ALLOWED_RECENT_DAYS),
    )


def _clamp_window_days(requested_days: int | None) -> int:
    settings = get_settings()
    default_days = min(settings.RECENT_PAPERS_WINDOW_DAYS, MAX_ALLOWED_RECENT_DAYS)
    if requested_days is None:
        return default_days
    return max(1, min(int(requested_days), MAX_ALLOWED_RECENT_DAYS))


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    text = raw.strip()
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    return None


def _tokenize_keywords(text: str) -> set[str]:
    stopwords = {
        "the", "and", "for", "with", "that", "this", "from", "using", "into",
        "over", "under", "based", "model", "models", "paper", "study", "method",
        "methods", "approach", "results", "data", "analysis", "learning", "neural",
        "network", "networks", "new", "via", "towards", "toward", "evaluating",
    }
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower()) if t not in stopwords}


def _relevance_score(query: str, title: str, abstract: str | None) -> float:
    q_tokens = _tokenize_keywords(query)
    if not q_tokens:
        return 0.0
    doc_tokens = _tokenize_keywords(f"{title} {abstract or ''}")
    overlap = len(q_tokens & doc_tokens)
    return round(overlap / max(1, len(q_tokens)), 3)


def _enrich_external_candidate(
    *,
    paper_id: str,
    title: str,
    authors: List[str],
    published_date: date,
    today: date,
    source: str,
    abstract: str | None,
    url: str | None,
    venue: str | None,
    query: str,
) -> ExternalPaperCandidate:
    combined = f"{title}. {abstract or ''}"
    sents = _split_sentences(abstract or "")
    # Strictly keep only cue-matched findings/limitations; never promote arbitrary background sentences.
    findings = [s for s in sents if any(c in s.lower() for c in _FINDING_CUES)][:2]
    limitations = [s for s in sents if any(c in s.lower() for c in _LIMITATION_CUES)][:2]
    return ExternalPaperCandidate(
        paper_id=paper_id,
        title=title.strip(),
        authors=[a.strip() for a in authors if a and a.strip()][:8],
        published_date=published_date.isoformat(),
        days_old=max(0, (today - published_date).days),
        source=source,
        abstract=abstract.strip() if abstract else None,
        url=url,
        venue=venue,
        methodologies=_match_lexicon(combined, _METHODOLOGY_LEXICON),
        algorithms=_match_lexicon(combined, _ALGORITHM_LEXICON),
        datasets=_match_lexicon(combined, _DATASET_LEXICON),
        evaluation_metrics=_match_lexicon(combined, _METRIC_LEXICON),
        key_findings=findings,
        limitations=limitations,
        relevance_score=_relevance_score(query, title, abstract),
    )


def _build_search_query(paper: ResearchPaper) -> str:
    """Build a focused scholarly search query from a paper's title and Research DNA."""
    parts: List[str] = []
    if paper.title:
        parts.append(paper.title.strip())
    elif paper.original_filename:
        parts.append(re.sub(r"[_\-.]+", " ", paper.original_filename.replace(".pdf", "")))

    if paper.dna:
        parts.extend(paper.dna.algorithms[:3])
        parts.extend(paper.dna.datasets[:2])
    for topic in paper.topics[:2]:
        parts.append(topic.name)

    combined = " ".join(dict.fromkeys(p.strip() for p in parts if p.strip()))
    return combined[:220] or "machine learning research"


def _fetch_scispace_recent(
    query: str,
    window_start: date,
    window_end: date,
    limit: int,
) -> List[ExternalPaperCandidate]:
    """Query SciSpace API for recent papers published within [window_start, window_end]."""
    settings = get_settings()
    if not settings.scispace_configured:
        return []

    base_url = settings.SCISPACE_API_BASE_URL.rstrip("/")
    headers = {
        "Authorization": f"Bearer {settings.SCISPACE_API_KEY}",
        "x-api-key": settings.SCISPACE_API_KEY,
        "Accept": "application/json",
    }
    params: Dict[str, Any] = {
        "query": query,
        "q": query,
        "limit": limit * 2,
        "published_after": window_start.isoformat(),
        "published_before": window_end.isoformat(),
        "sort": "date",
    }
    endpoints = (f"{base_url}/papers/search", f"{base_url}/search")

    with httpx.Client(timeout=settings.SCISPACE_TIMEOUT_SECONDS) as client:
        for endpoint in endpoints:
            try:
                resp = client.get(endpoint, headers=headers, params=params)
                if resp.status_code == 404:
                    continue
                resp.raise_for_status()
                payload = resp.json()
                raw_items = (
                    payload.get("papers")
                    or payload.get("results")
                    or payload.get("data")
                    or []
                )
                if not isinstance(raw_items, list):
                    continue
                results: List[ExternalPaperCandidate] = []
                for idx, item in enumerate(raw_items):
                    if not isinstance(item, dict):
                        continue
                    pub_date = _parse_iso_date(
                        item.get("published_date")
                        or item.get("publication_date")
                        or item.get("date")
                    )
                    if pub_date is None or pub_date < window_start or pub_date > window_end:
                        continue
                    title = str(item.get("title") or "").strip()
                    if not title:
                        continue
                    raw_authors = item.get("authors") or []
                    authors: List[str] = []
                    for a in raw_authors:
                        if isinstance(a, str):
                            authors.append(a)
                        elif isinstance(a, dict) and a.get("name"):
                            authors.append(str(a["name"]))
                    results.append(
                        _enrich_external_candidate(
                            paper_id=str(item.get("id") or item.get("paper_id") or f"scispace-{idx}"),
                            title=title,
                            authors=authors,
                            published_date=pub_date,
                            today=window_end,
                            source="scispace",
                            abstract=item.get("abstract") or item.get("summary"),
                            url=item.get("url") or item.get("pdf_url") or item.get("doi_url"),
                            venue=item.get("venue") or item.get("journal"),
                            query=query,
                        )
                    )
                if results:
                    results.sort(key=lambda r: (-r.relevance_score, r.days_old))
                    return results[:limit]
            except httpx.HTTPError as exc:
                logger.warning("SciSpace API request failed (%s): %s", endpoint, exc)
            except Exception as exc:
                logger.warning("Unexpected SciSpace parse error (%s): %s", endpoint, exc)
    return []


def _reconstruct_openalex_abstract(inv_index: Any) -> str | None:
    if not isinstance(inv_index, dict) or not inv_index:
        return None
    positions: List[Tuple[int, str]] = []
    for word, idxs in inv_index.items():
        if isinstance(idxs, list):
            for idx in idxs:
                if isinstance(idx, int):
                    positions.append((idx, str(word)))
    if not positions:
        return None
    positions.sort(key=lambda x: x[0])
    return " ".join(word for _, word in positions)[:1800]


def _fetch_openalex_recent(
    query: str,
    window_start: date,
    window_end: date,
    limit: int,
) -> List[ExternalPaperCandidate]:
    """Fallback scholarly discovery using OpenAlex filtered strictly to [window_start, window_end]."""
    params = {
        "search": query,
        "filter": f"from_publication_date:{window_start.isoformat()},to_publication_date:{window_end.isoformat()}",
        "sort": "publication_date:desc",
        "per-page": str(min(25, limit * 3)),
    }
    try:
        with httpx.Client(timeout=20) as client:
            resp = client.get("https://api.openalex.org/works", params=params)
            resp.raise_for_status()
            data = resp.json()
        raw_items = data.get("results") or []
        results: List[ExternalPaperCandidate] = []
        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                continue
            pub_date = _parse_iso_date(item.get("publication_date"))
            if pub_date is None or pub_date < window_start or pub_date > window_end:
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            authors = [
                str(au.get("author", {}).get("display_name"))
                for au in (item.get("authorships") or [])
                if isinstance(au, dict) and isinstance(au.get("author"), dict) and au["author"].get("display_name")
            ]
            abstract = _reconstruct_openalex_abstract(item.get("abstract_inverted_index"))
            loc = item.get("primary_location") or {}
            source_meta = loc.get("source") if isinstance(loc, dict) else {}
            venue = source_meta.get("display_name") if isinstance(source_meta, dict) else None
            url = item.get("doi") or (loc.get("landing_page_url") if isinstance(loc, dict) else None) or item.get("id")
            results.append(
                _enrich_external_candidate(
                    paper_id=str(item.get("id") or f"openalex-{idx}"),
                    title=title,
                    authors=authors,
                    published_date=pub_date,
                    today=window_end,
                    source="openalex",
                    abstract=abstract,
                    url=str(url) if url else None,
                    venue=str(venue) if venue else None,
                    query=query,
                )
            )
        results.sort(key=lambda r: (-r.relevance_score, r.days_old))
        return results[:limit]
    except Exception as exc:
        logger.warning("OpenAlex recent-paper fallback failed: %s", exc)
        return []


def _fetch_arxiv_recent(
    query: str,
    window_start: date,
    window_end: date,
    limit: int,
) -> List[ExternalPaperCandidate]:
    """Fallback scholarly discovery using arXiv Atom API filtered strictly to [window_start, window_end]."""
    terms = [t for t in re.findall(r"[A-Za-z0-9]{3,}", query)][:6]
    if not terms:
        return []
    arxiv_query = " AND ".join(f"all:{t}" for t in terms)
    params = {
        "search_query": arxiv_query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": str(min(25, limit * 3)),
    }
    try:
        with httpx.Client(timeout=20) as client:
            resp = client.get("https://export.arxiv.org/api/query", params=params)
            resp.raise_for_status()
            xml_text = resp.text
        root = ET.fromstring(xml_text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        results: List[ExternalPaperCandidate] = []
        for idx, entry in enumerate(root.findall("atom:entry", ns)):
            pub_raw = entry.findtext("atom:published", default="", namespaces=ns)
            pub_date = _parse_iso_date(pub_raw)
            if pub_date is None or pub_date < window_start or pub_date > window_end:
                continue
            title = re.sub(r"\s+", " ", entry.findtext("atom:title", default="", namespaces=ns)).strip()
            if not title:
                continue
            abstract = re.sub(r"\s+", " ", entry.findtext("atom:summary", default="", namespaces=ns)).strip()
            authors = [
                el.findtext("atom:name", default="", namespaces=ns).strip()
                for el in entry.findall("atom:author", ns)
            ]
            entry_id = entry.findtext("atom:id", default=f"arxiv-{idx}", namespaces=ns).strip()
            results.append(
                _enrich_external_candidate(
                    paper_id=entry_id,
                    title=title,
                    authors=authors,
                    published_date=pub_date,
                    today=window_end,
                    source="arxiv",
                    abstract=abstract or None,
                    url=entry_id if entry_id.startswith("http") else None,
                    venue="arXiv",
                    query=query,
                )
            )
        results.sort(key=lambda r: (-r.relevance_score, r.days_old))
        return results[:limit]
    except Exception as exc:
        logger.warning("arXiv recent-paper fallback failed: %s", exc)
        return []


def search_recent_papers(
    query: str,
    max_days: int = MAX_ALLOWED_RECENT_DAYS,
    limit: int = 5,
) -> Tuple[List[ExternalPaperCandidate], str, date, date, int]:
    """Fetch recent papers strictly within [today - clamped_days, today].

    Returns (papers, discovery_source, window_start, window_end, clamped_days).
    """
    settings = get_settings()
    clamped_days = _clamp_window_days(max_days)
    window_end = datetime.now(timezone.utc).date()
    window_start = window_end - timedelta(days=clamped_days)

    if settings.scispace_configured:
        hits = _filter_relevant_candidates(
            _fetch_scispace_recent(query, window_start, window_end, limit),
            limit,
        )
        if hits:
            return hits, "scispace", window_start, window_end, clamped_days

    if settings.ENABLE_EXTERNAL_FALLBACK_APIS:
        oa_hits = _filter_relevant_candidates(
            _fetch_openalex_recent(query, window_start, window_end, limit),
            limit,
        )
        if oa_hits:
            return oa_hits, "openalex", window_start, window_end, clamped_days

        ax_hits = _filter_relevant_candidates(
            _fetch_arxiv_recent(query, window_start, window_end, limit),
            limit,
        )
        if ax_hits:
            return ax_hits, "arxiv", window_start, window_end, clamped_days

    return [], "none", window_start, window_end, clamped_days


_NULL_VALUE_MARKERS = (
    "not extracted",
    "none extracted",
    "not specified",
    "no external papers",
    "no other papers",
    "abstract-level external metadata",
    "not stated",
    "n/a",
    "—",
)


def _is_null_value(text: str | None) -> bool:
    """Return True when a field value is empty or a placeholder rather than real extracted data."""
    if not text:
        return True
    norm = text.strip().lower()
    if not norm:
        return True
    return any(norm.startswith(marker) or norm == marker for marker in _NULL_VALUE_MARKERS)


def _compute_jaccard_overlap(
    target_items: Sequence[str],
    other_items: Sequence[str],
) -> Tuple[float | None, str, str, str]:
    """Compute exact Jaccard overlap percentage and formula between two non-empty item lists.

    Returns (overlap_pct, overlap_formula, overlap_notes, gap_or_delta).
    """
    t_set = {x.strip().lower(): x.strip() for x in target_items if x and x.strip()}
    o_set = {x.strip().lower(): x.strip() for x in other_items if x and x.strip()}
    if not t_set or not o_set:
        return None, "", "", ""
    shared_keys = t_set.keys() & o_set.keys()
    union_keys = t_set.keys() | o_set.keys()
    shared = sorted(t_set[k] for k in shared_keys)
    only_target = sorted(t_set[k] for k in (t_set.keys() - o_set.keys()))
    only_other = sorted(o_set[k] for k in (o_set.keys() - t_set.keys()))

    pct = round((len(shared_keys) / len(union_keys)) * 100.0, 1)
    formula = f"{len(shared_keys)} shared / {len(union_keys)} unique total items × 100 = {pct:.1f}%"

    overlap_txt = (
        f"Shared ({len(shared)}): {', '.join(shared[:6])}"
        if shared
        else "0 exact shared items (valid contrast across non-empty extracted sets)."
    )
    delta_parts: List[str] = []
    if only_target:
        delta_parts.append(f"Only in uploaded PDF: {', '.join(only_target[:5])}")
    if only_other:
        delta_parts.append(f"Only in compared papers: {', '.join(only_other[:5])}")
    delta_txt = " | ".join(delta_parts) if delta_parts else "Exact 100% match across extracted items."
    return pct, formula, overlap_txt, delta_txt


def _overall_overlap_metrics(rows: Sequence[AspectComparisonRow]) -> Tuple[float | None, str]:
    """Compute exact mean overlap percentage across valid comparable list aspects."""
    scored = [r for r in rows if r.overlap_pct is not None]
    if not scored:
        return None, "No non-empty list aspects available on both sides to compute a numeric overlap percentage."
    mean_pct = round(sum(r.overlap_pct for r in scored if r.overlap_pct is not None) / len(scored), 1)
    parts = [f"{r.label} ({r.overlap_pct:.1f}%)" for r in scored]
    formula = f"Mean Jaccard overlap across {len(scored)} comparable aspect(s): {', '.join(parts)} = {mean_pct:.1f}%"
    return mean_pct, formula


def _sanitize_aspect_rows(
    candidate_rows: Sequence[AspectComparisonRow],
    fallback_rows: Sequence[AspectComparisonRow],
    target_aspects: Dict[str, str],
) -> List[AspectComparisonRow]:
    """Preserve exact valid non-null fallback rows and prevent LLM fabrication or null injection."""
    by_key = {row.aspect.strip().lower(): row for row in candidate_rows if row.aspect}
    sanitized: List[AspectComparisonRow] = []
    for base in fallback_rows:
        llm_row = by_key.get(base.aspect)
        if llm_row is None:
            sanitized.append(base)
            continue
        target_val = target_aspects.get(base.aspect, "")
        if _is_null_value(target_val):
            # Never include a null target comparison row
            continue
        compared_val = llm_row.compared_summary.strip() or base.compared_summary
        if _is_null_value(compared_val):
            continue
        sanitized.append(
            AspectComparisonRow(
                aspect=base.aspect,
                label=base.label,
                meaning=base.meaning or ASPECT_MEANINGS.get(base.aspect, ""),
                target_value=llm_row.target_value.strip() or base.target_value,
                compared_summary=compared_val,
                overlap_notes=llm_row.overlap_notes.strip() or base.overlap_notes,
                gap_or_delta=llm_row.gap_or_delta.strip() or base.gap_or_delta,
                reason=llm_row.reason.strip() or base.reason,
                # Always keep deterministic mathematically verified overlap percentage & formula
                overlap_pct=base.overlap_pct,
                overlap_formula=base.overlap_formula,
            )
        )
    return sanitized


def _filter_relevant_candidates(
    candidates: Sequence[ExternalPaperCandidate],
    limit: int,
) -> List[ExternalPaperCandidate]:
    """Drop unrelated papers (zero substantive keyword overlap) before returning results."""
    relevant = [c for c in candidates if c.relevance_score > 0.0]
    relevant.sort(key=lambda r: (-r.relevance_score, r.days_old))
    return relevant[:limit]


def _display_title(paper: ResearchPaper) -> str:
    return paper.title or paper.original_filename


def _fmt_list(items: Sequence[str], empty: str = "Not extracted") -> str:
    clean = [x.strip() for x in items if x and x.strip()]
    return ", ".join(clean) if clean else empty


def _build_paper_aspect_dict(paper: ResearchPaper) -> Dict[str, str]:
    dna = paper.dna
    return {
        "research_problem": (dna.research_problem if dna and dna.research_problem else "Not extracted"),
        "research_objective": (dna.research_objective if dna and dna.research_objective else "Not extracted"),
        "methodology": (dna.methodology if dna and dna.methodology else _fmt_list([m.name for m in paper.methodologies])),
        "algorithms": _fmt_list(dna.algorithms if dna else [a.name for a in paper.algorithms]),
        "datasets": _fmt_list(dna.datasets if dna else [d.name for d in paper.datasets]),
        "experimental_setup": (dna.experimental_setup if dna and dna.experimental_setup else "Not extracted"),
        "evaluation_metrics": _fmt_list(dna.evaluation_metrics if dna else []),
        "results_summary": (dna.results_summary if dna and dna.results_summary else "Not extracted"),
        "key_findings": _fmt_list(dna.key_findings if dna else []),
        "limitations": _fmt_list(dna.limitations if dna else []),
        "future_directions": _fmt_list(dna.future_directions if dna else []),
        "topics": _fmt_list([t.name for t in paper.topics]),
    }


_ASPECT_ORDER: Sequence[Tuple[str, str]] = (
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


def _list_overlap_summary(target_items: Sequence[str], other_items: Sequence[str]) -> Tuple[str, str]:
    t_set = {x.strip().lower(): x.strip() for x in target_items if x.strip()}
    o_set = {x.strip().lower(): x.strip() for x in other_items if x.strip()}
    shared = sorted(t_set[k] for k in (t_set.keys() & o_set.keys()))
    only_target = sorted(t_set[k] for k in (t_set.keys() - o_set.keys()))
    only_other = sorted(o_set[k] for k in (o_set.keys() - t_set.keys()))

    overlap_txt = f"Shared: {', '.join(shared[:6])}" if shared else "No exact shared items detected."
    delta_parts: List[str] = []
    if only_target:
        delta_parts.append(f"Unique to uploaded PDF: {', '.join(only_target[:5])}")
    if only_other:
        delta_parts.append(f"Introduced/used in compared papers: {', '.join(only_other[:5])}")
    return overlap_txt, " | ".join(delta_parts) if delta_parts else "Aligned across compared papers."


def _build_heuristic_auto_aspects(
    target: ResearchPaper,
    others: Sequence[ResearchPaper],
) -> Tuple[List[AspectComparisonRow], List[str], List[str], List[str]]:
    """Build strictly valid, non-null aspect comparisons with exact Jaccard percentages and meanings.

    Returns (valid_rows, omitted_null_aspects, shared_strengths, key_differences).
    """
    target_aspects = _build_paper_aspect_dict(target)
    rows: List[AspectComparisonRow] = []
    omitted: List[str] = []
    shared_strengths: List[str] = []
    key_differences: List[str] = []

    other_methods = [m.name for p in others for m in p.methodologies]
    other_algs = [a for p in others for a in (p.dna.algorithms if p.dna else [x.name for x in p.algorithms])]
    other_ds = [d for p in others for d in (p.dna.datasets if p.dna else [x.name for x in p.datasets])]
    other_metrics = [m for p in others for m in (p.dna.evaluation_metrics if p.dna else [])]
    other_topics = [t.name for p in others for t in p.topics]

    target_algs = target.dna.algorithms if target.dna else [x.name for x in target.algorithms]
    target_ds = target.dna.datasets if target.dna else [x.name for x in target.datasets]
    target_metrics = target.dna.evaluation_metrics if target.dna else []
    target_methods = [m.name for m in target.methodologies]
    target_topics = [t.name for t in target.topics]

    list_pairs = {
        "methodology": (target_methods, other_methods),
        "algorithms": (target_algs, other_algs),
        "datasets": (target_ds, other_ds),
        "evaluation_metrics": (target_metrics, other_metrics),
        "topics": (target_topics, other_topics),
    }

    for key, label in _ASPECT_ORDER:
        t_val = target_aspects[key]
        if key in list_pairs:
            t_list, o_list = list_pairs[key]
            t_clean = list(dict.fromkeys(x.strip() for x in t_list if x and x.strip()))
            o_clean = list(dict.fromkeys(x.strip() for x in o_list if x and x.strip()))
            # Skip null comparisons where either side has no extracted entities
            if not t_clean or not o_clean:
                omitted.append(label)
                continue
            pct, formula, overlap_txt, delta_txt = _compute_jaccard_overlap(t_clean, o_clean)
            if overlap_txt.startswith("Shared ("):
                shared_strengths.append(f"{label} — {overlap_txt}")
            if "Only in uploaded PDF" in delta_txt or "Only in compared papers" in delta_txt:
                key_differences.append(f"{label}: {delta_txt}")
            rows.append(
                AspectComparisonRow(
                    aspect=key,
                    label=label,
                    meaning=ASPECT_MEANINGS.get(key, ""),
                    target_value=", ".join(t_clean),
                    compared_summary=", ".join(o_clean[:10]),
                    overlap_notes=overlap_txt,
                    gap_or_delta=delta_txt,
                    reason=f"Both the uploaded PDF and {len(others)} existing paper(s) contain extracted {label.lower()} data.",
                    overlap_pct=pct,
                    overlap_formula=formula,
                )
            )
        else:
            if _is_null_value(t_val):
                omitted.append(label)
                continue
            other_texts = []
            for p in others:
                val = _build_paper_aspect_dict(p)[key]
                if not _is_null_value(val):
                    other_texts.append(f"{_display_title(p)}: {val[:200]}")
            if not other_texts:
                omitted.append(label)
                continue
            compared_txt = " ; ".join(other_texts[:3])
            rows.append(
                AspectComparisonRow(
                    aspect=key,
                    label=label,
                    meaning=ASPECT_MEANINGS.get(key, ""),
                    target_value=t_val,
                    compared_summary=compared_txt,
                    overlap_notes=f"Present in uploaded PDF and {len(other_texts)}/{len(others)} existing paper(s).",
                    gap_or_delta="Qualitative text aspect — compare scope, assumptions, and rigor directly.",
                    reason=f"Non-empty text extracted from both the uploaded PDF and {len(other_texts)} existing paper(s).",
                    overlap_pct=None,
                    overlap_formula="",
                )
            )
    return rows, omitted, shared_strengths[:6], key_differences[:6]


def auto_compare_with_existing(
    db: Session,
    user_id: int,
    target_paper_id: int,
) -> AutoCompareResponse:
    """Automatically compare an uploaded PDF against all existing user papers across all 12 aspects."""
    target = get_user_paper(db, user_id, target_paper_id)
    if target.dna is None and target.sections:
        target = analyze_paper_science(db, target)

    all_papers = list(
        db.execute(
            select(ResearchPaper).where(ResearchPaper.user_id == user_id).order_by(ResearchPaper.id.asc())
        ).scalars().all()
    )
    others = [p for p in all_papers if p.id != target.id]
    for p in others:
        if p.dna is None and p.sections:
            analyze_paper_science(db, p)

    _completeness, missing_in_target = compute_paper_completeness(target)

    if not others:
        return AutoCompareResponse(
            target_paper_id=target.id,
            target_paper_title=_display_title(target),
            existing_papers_count=0,
            synthesis_mode="heuristic",
            overall_summary=(
                f"'{_display_title(target)}' has been analyzed. "
                "No existing papers were found in your library to produce a valid comparison yet."
            ),
            valid_aspects_compared=0,
            omitted_null_aspects=[label for _key, label in _ASPECT_ORDER],
            overall_overlap_pct=None,
            overall_overlap_formula="No existing papers available for percentage comparison.",
            similarity_highlights=[],
            aspect_comparisons=[],
            shared_strengths=[],
            key_differences=[],
            missing_aspects_in_target=missing_in_target,
            conflict_candidates=[],
            epistemic_type=EpistemicType.AI_INTERPRETATION,
            notes="Upload at least one more paper or run 'Compare with Latest Papers (<= 2 Months)'.",
        )

    corpus_cmp = build_cross_paper_comparison(db, user_id)
    relevant_pairs = [
        pair for pair in corpus_cmp.similarity_matrix.top_pairs
        if pair.source_paper_id == target.id or pair.target_paper_id == target.id
    ][:5]
    relevant_conflicts = [
        c for c in corpus_cmp.conflict_candidates
        if c.paper_a_id == target.id or c.paper_b_id == target.id
    ]

    heuristic_rows, omitted_null, shared_strengths, key_differences = _build_heuristic_auto_aspects(target, others)
    overall_pct, overall_formula = _overall_overlap_metrics(heuristic_rows)
    overall_summary = (
        f"Produced {len(heuristic_rows)} valid comparison(s) for '{_display_title(target)}' against "
        f"{len(others)} existing paper(s) ({len(omitted_null)} null/empty aspect(s) omitted). "
        + (
            f"Overall Jaccard overlap: {overall_pct:.1f}%. "
            if overall_pct is not None
            else ""
        )
        + (
            f"Top cosine similarity: {relevant_pairs[0].similarity_score * 100:.1f}% with "
            f"'{relevant_pairs[0].target_title if relevant_pairs[0].source_paper_id == target.id else relevant_pairs[0].source_title}'."
            if relevant_pairs
            else ""
        )
    )
    synthesis_mode = "heuristic"

    # Attempt Gemini synthesis when GEMINI_API_KEY is configured
    target_aspects = _build_paper_aspect_dict(target)
    target_json = json.dumps(target_aspects, indent=2)
    others_json = json.dumps(
        [{"title": _display_title(p), **_build_paper_aspect_dict(p)} for p in others[:6]],
        indent=2,
    )
    prompt = (
        "Compare the TARGET uploaded research paper against the EXISTING corpus papers ONLY on valid, non-empty aspects "
        "(omit any aspect that is missing or null on either side). "
        "STRICT PRECISION RULES:\n"
        "- Do NOT invent metrics, findings, datasets, or citations.\n"
        "- Do NOT propose speculative, unrelated, or hypothetical solutions.\n"
        "- Do NOT equate results evaluated on different datasets/tasks as direct numerical comparisons.\n"
        "- Provide a clear `meaning` (what the aspect tells the user) and `reason` (why this comparison is valid).\n"
        "Respond strictly in JSON matching this schema:\n"
        f"{json.dumps(_GeminiAutoCompareSynthesis.model_json_schema(), indent=2)}\n\n"
        f"TARGET PAPER:\n{wrap_untrusted_document(target.id, target_json, max_chars=8000)}\n\n"
        f"EXISTING PAPERS:\n{wrap_untrusted_document(0, others_json, max_chars=12000)}"
    )
    gemini_result = invoke_structured_gemini(prompt, _GeminiAutoCompareSynthesis)
    if gemini_result is not None and gemini_result.overall_summary:
        synthesis_mode = "gemini"
        overall_summary = gemini_result.overall_summary
        if gemini_result.aspect_comparisons:
            heuristic_rows = _sanitize_aspect_rows(
                gemini_result.aspect_comparisons, heuristic_rows, target_aspects
            )
            overall_pct, overall_formula = _overall_overlap_metrics(heuristic_rows)
        if gemini_result.shared_strengths:
            shared_strengths = gemini_result.shared_strengths
        if gemini_result.key_differences:
            key_differences = gemini_result.key_differences

    return AutoCompareResponse(
        target_paper_id=target.id,
        target_paper_title=_display_title(target),
        existing_papers_count=len(others),
        synthesis_mode=synthesis_mode,
        overall_summary=overall_summary.strip(),
        valid_aspects_compared=len(heuristic_rows),
        omitted_null_aspects=omitted_null,
        overall_overlap_pct=overall_pct,
        overall_overlap_formula=overall_formula,
        similarity_highlights=relevant_pairs,
        aspect_comparisons=heuristic_rows,
        shared_strengths=shared_strengths,
        key_differences=key_differences,
        missing_aspects_in_target=missing_in_target,
        conflict_candidates=relevant_conflicts,
        epistemic_type=EpistemicType.AI_INTERPRETATION,
        notes=(
            f"Only valid non-null comparisons are displayed ({len(heuristic_rows)} shown, {len(omitted_null)} omitted). "
            f"Synthesis mode: {synthesis_mode}."
        ),
    )


def compare_with_latest_papers(
    db: Session,
    user_id: int,
    target_paper_id: int,
    max_days: int = MAX_ALLOWED_RECENT_DAYS,
    limit: int = 5,
    custom_query: str | None = None,
) -> LatestPapersCompareResponse:
    """Discover latest related papers (strictly <= 2 months / 60 days) and compare every aspect."""
    target = get_user_paper(db, user_id, target_paper_id)
    if target.dna is None and target.sections:
        target = analyze_paper_science(db, target)

    search_query = (custom_query or "").strip() or _build_search_query(target)
    latest_papers, source, window_start, window_end, clamped_days = search_recent_papers(
        search_query, max_days=max_days, limit=max(1, min(limit, 10))
    )

    _completeness, missing_in_target = compute_paper_completeness(target)
    target_aspects = _build_paper_aspect_dict(target)

    if not latest_papers:
        return LatestPapersCompareResponse(
            target_paper_id=target.id,
            target_paper_title=_display_title(target),
            search_query=search_query,
            window_start=window_start.isoformat(),
            window_end=window_end.isoformat(),
            max_days=clamped_days,
            discovery_source=source,
            synthesis_mode="heuristic",
            latest_papers_found=0,
            valid_aspects_compared=0,
            omitted_null_aspects=[label for _key, label in _ASPECT_ORDER],
            overall_overlap_pct=None,
            overall_overlap_formula="No recent external papers retrieved inside the 2-month window.",
            latest_papers=[],
            overall_summary=(
                f"Searched for latest papers between {window_start.isoformat()} and {window_end.isoformat()} "
                f"(maximum {clamped_days} days / 2 months) for '{search_query}', but no relevant external papers were retrieved."
            ),
            aspect_comparisons=[],
            novelty_assessment=(
                "Unable to assess novelty against recent external papers until SciSpace or public scholarly APIs "
                "return relevant results within the 2-month window."
            ),
            advancements_in_latest=[],
            recommended_followups=[
                "Configure SCISPACE_API_KEY in backend .env for primary latest-paper discovery.",
                "Ensure outbound network access is available if using OpenAlex/arXiv fallback.",
            ],
            missing_aspects_in_target=missing_in_target,
            epistemic_type=EpistemicType.AI_INTERPRETATION,
            notes=f"Recency strictly capped at {clamped_days} days ({window_start.isoformat()} to {window_end.isoformat()}). Zero null comparison rows displayed.",
        )

    # Strict non-null aspect-by-aspect comparison against latest <= 2-month papers
    latest_algs = [a for p in latest_papers for a in p.algorithms]
    latest_ds = [d for p in latest_papers for d in p.datasets]
    latest_metrics = [m for p in latest_papers for m in p.evaluation_metrics]
    latest_methods = [m for p in latest_papers for m in p.methodologies]
    latest_findings = [f for p in latest_papers for f in p.key_findings]
    latest_lims = [l for p in latest_papers for l in p.limitations]

    target_algs = target.dna.algorithms if target.dna else [x.name for x in target.algorithms]
    target_ds = target.dna.datasets if target.dna else [x.name for x in target.datasets]
    target_metrics = target.dna.evaluation_metrics if target.dna else []
    target_methods = [m.name for m in target.methodologies]

    list_pairs = {
        "methodology": (target_methods, latest_methods),
        "algorithms": (target_algs, latest_algs),
        "datasets": (target_ds, latest_ds),
        "evaluation_metrics": (target_metrics, latest_metrics),
        "key_findings": (target.dna.key_findings if target.dna else [], latest_findings),
        "limitations": (target.dna.limitations if target.dna else [], latest_lims),
    }

    rows: List[AspectComparisonRow] = []
    omitted_null: List[str] = []
    advancements: List[str] = []
    for key, label in _ASPECT_ORDER:
        if key not in list_pairs:
            # External scholarly search APIs provide title+abstract metadata only; omit unextracted full-text sections
            omitted_null.append(label)
            continue
        t_list, o_list = list_pairs[key]
        t_clean = list(dict.fromkeys(x.strip() for x in t_list if x and x.strip()))
        o_clean = list(dict.fromkeys(x.strip() for x in o_list if x and x.strip()))
        if not t_clean or not o_clean:
            omitted_null.append(label)
            continue
        pct, formula, overlap_txt, delta_txt = _compute_jaccard_overlap(t_clean, o_clean)
        if "Only in compared papers: " in delta_txt:
            advancements.append(f"{label}: {delta_txt.split('Only in compared papers: ')[-1]}")
        rows.append(
            AspectComparisonRow(
                aspect=key,
                label=label,
                meaning=ASPECT_MEANINGS.get(key, ""),
                target_value=", ".join(t_clean),
                compared_summary=", ".join(o_clean[:8]),
                overlap_notes=overlap_txt,
                gap_or_delta=delta_txt,
                reason=f"Both the uploaded PDF and {len(latest_papers)} recent {source} paper(s) report {label.lower()} data.",
                overlap_pct=pct,
                overlap_formula=formula,
            )
        )

    overall_pct, overall_formula = _overall_overlap_metrics(rows)
    overall_summary = (
        f"Produced {len(rows)} valid comparison(s) between '{_display_title(target)}' and {len(latest_papers)} "
        f"recent paper(s) published within {clamped_days} days ({window_start.isoformat()} to {window_end.isoformat()}) "
        f"via {source} ({len(omitted_null)} null/abstract-unavailable aspect(s) omitted)."
        + (f" Overall Jaccard overlap: {overall_pct:.1f}%." if overall_pct is not None else "")
    )
    novelty_assessment = (
        f"Based on {len(rows)} valid aspect comparison(s) across {len(latest_papers)} recent paper(s), "
        "review the unique items and Jaccard overlap percentages below to assess differentiation."
    )
    recommended_followups = [
        f"Inspect the most relevant recent paper: '{latest_papers[0].title}' ({latest_papers[0].published_date}).",
        "Benchmark against newly appearing datasets or metrics reported in the last 2 months.",
    ]
    synthesis_mode = "heuristic"

    # Optional Gemini synthesis for richer aspect comparison & novelty assessment
    latest_payload = json.dumps([p.model_dump() for p in latest_papers], indent=2)
    target_payload = json.dumps(target_aspects, indent=2)
    prompt = (
        f"Compare the UPLOADED PDF against the LATEST research papers published strictly between "
        f"{window_start.isoformat()} and {window_end.isoformat()} (<= {clamped_days} days / 2 months). "
        "Include ONLY valid, non-empty comparisons where both sides have extracted information. "
        "STRICT PRECISION RULES:\n"
        "- Do NOT fabricate numbers, findings, datasets, or citations.\n"
        "- Do NOT propose speculative, unrelated, or hypothetical solutions.\n"
        "- Do NOT claim contradiction or superiority across different datasets or incompatible metrics.\n"
        "- Include a clear `meaning` and `reason` for every comparison row.\n"
        "Return strictly valid JSON matching this schema:\n"
        f"{json.dumps(_GeminiLatestSynthesis.model_json_schema(), indent=2)}\n\n"
        f"UPLOADED PDF ASPECTS:\n{wrap_untrusted_document(target.id, target_payload, max_chars=7000)}\n\n"
        f"LATEST PAPERS ({source}):\n{wrap_untrusted_document(0, latest_payload, max_chars=12000)}"
    )
    gemini_res = invoke_structured_gemini(prompt, _GeminiLatestSynthesis)
    if gemini_res is not None and gemini_res.overall_summary:
        synthesis_mode = "gemini"
        overall_summary = gemini_res.overall_summary
        novelty_assessment = gemini_res.novelty_assessment or novelty_assessment
        if gemini_res.aspect_comparisons:
            rows = _sanitize_aspect_rows(
                gemini_res.aspect_comparisons, rows, target_aspects
            )
            overall_pct, overall_formula = _overall_overlap_metrics(rows)
        if gemini_res.advancements_in_latest:
            advancements = gemini_res.advancements_in_latest
        if gemini_res.recommended_followups:
            recommended_followups = gemini_res.recommended_followups

    return LatestPapersCompareResponse(
        target_paper_id=target.id,
        target_paper_title=_display_title(target),
        search_query=search_query,
        window_start=window_start.isoformat(),
        window_end=window_end.isoformat(),
        max_days=clamped_days,
        discovery_source=source,
        synthesis_mode=synthesis_mode,
        latest_papers_found=len(latest_papers),
        valid_aspects_compared=len(rows),
        omitted_null_aspects=omitted_null,
        overall_overlap_pct=overall_pct,
        overall_overlap_formula=overall_formula,
        latest_papers=latest_papers,
        overall_summary=overall_summary.strip(),
        aspect_comparisons=rows,
        novelty_assessment=novelty_assessment,
        advancements_in_latest=advancements[:6],
        recommended_followups=recommended_followups[:6],
        missing_aspects_in_target=missing_in_target,
        epistemic_type=EpistemicType.AI_INTERPRETATION,
        notes=(
            f"Discovery source: {source}. Synthesis mode: {synthesis_mode}. "
            f"Strictly capped at <= {clamped_days} days ({window_start.isoformat()} to {window_end.isoformat()}). "
            f"Only valid non-null comparisons shown ({len(rows)} displayed, {len(omitted_null)} omitted)."
        ),
    )
