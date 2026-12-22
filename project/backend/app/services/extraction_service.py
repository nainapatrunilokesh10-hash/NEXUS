"""Scientific information extraction, entity normalization, Research DNA, and evidence mapping.

Operates cleanly in two modes:
- `llm`: when an external LLM provider + API key are configured in `.env`.
- `heuristic`: deterministic local NLP fallback when no LLM key is configured or a call fails.

All extracted evidence records preserve source passages and page numbers where available.
"""

import json
import logging
import re
from typing import Dict, Iterable, List, Sequence, Tuple, Type, TypeVar

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import Algorithm, Dataset, Methodology, ResearchTopic
from app.models.enums import (
    ConfidenceLevel,
    EpistemicType,
    ExtractionMode,
    ProcessingStatus,
)
from app.models.intelligence import Evidence
from app.models.paper import ExtractedSection, ResearchDNA, ResearchPaper
from app.schemas.dna import ExtractedSciencePayload
from app.services.llm_client import invoke_structured_llm, wrap_untrusted_document

logger = logging.getLogger(__name__)
EntityT = TypeVar("EntityT", Methodology, Dataset, Algorithm, ResearchTopic)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")

# Curated canonical lexicons for deterministic offline scientific extraction
_ALGORITHM_LEXICON: Sequence[Tuple[str, str]] = (
    (r"\bgraph attention network(?:s)?\b|\bgat\b", "Graph Attention Network"),
    (r"\bgraph neural network(?:s)?\b|\bgnn(?:s)?\b", "Graph Neural Network"),
    (r"\bgraph convolutional network(?:s)?\b|\bgcn(?:s)?\b", "Graph Convolutional Network"),
    (r"\btransformer(?:s)?\b", "Transformer"),
    (r"\bbert\b", "BERT"),
    (r"\broberta\b", "RoBERTa"),
    (r"\bgpt(?:-[234o])?\b", "GPT"),
    (r"\blstm(?:s)?\b|\blong short-term memory\b", "LSTM"),
    (r"\bgru(?:s)?\b|\bgated recurrent unit(?:s)?\b", "GRU"),
    (r"\bconvolutional neural network(?:s)?\b|\bcnn(?:s)?\b", "CNN"),
    (r"\bresnet(?:-\d+)?\b", "ResNet"),
    (r"\bvision transformer(?:s)?\b|\bvit\b", "Vision Transformer"),
    (r"\brandom forest(?:s)?\b", "Random Forest"),
    (r"\bxgboost\b", "XGBoost"),
    (r"\blightgbm\b", "LightGBM"),
    (r"\bsupport vector machine(?:s)?\b|\bsvm(?:s)?\b", "Support Vector Machine"),
    (r"\blogistic regression\b", "Logistic Regression"),
    (r"\blinear regression\b", "Linear Regression"),
    (r"\bdecision tree(?:s)?\b", "Decision Tree"),
    (r"\bk-means\b", "K-Means"),
    (r"\bdiffusion model(?:s)?\b", "Diffusion Model"),
    (r"\bautoencoder(?:s)?\b|\bvae\b", "Autoencoder"),
    (r"\breinforcement learning\b|\bppo\b|\bdqn\b", "Reinforcement Learning"),
    (r"\bgradient boosting\b", "Gradient Boosting"),
    (r"\battention mechanism\b", "Attention Mechanism"),
    (r"\bhuber loss\b", "Huber Loss"),
)

_METRIC_LEXICON: Sequence[Tuple[str, str]] = (
    (r"\brmse\b|root mean squared error", "RMSE"),
    (r"\bmae\b|mean absolute error", "MAE"),
    (r"\bmse\b|mean squared error", "MSE"),
    (r"\bf1(?:[- ]score)?\b", "F1-Score"),
    (r"\baccuracy\b", "Accuracy"),
    (r"\bprecision\b", "Precision"),
    (r"\brecall\b", "Recall"),
    (r"\bauc(?:-roc)?\b|\broc-auc\b", "AUC-ROC"),
    (r"\bauprc\b", "AUPRC"),
    (r"\bbleu\b", "BLEU"),
    (r"\brouge(?:-[l12])?\b", "ROUGE"),
    (r"\bperplexity\b", "Perplexity"),
    (r"\br[\^2²]\b|r-squared", "R2"),
    (r"\bmap\b|mean average precision", "mAP"),
    (r"\biou\b|intersection over union", "IoU"),
    (r"\bspecificity\b", "Specificity"),
    (r"\bsensitivity\b", "Sensitivity"),
    (r"\blatency\b", "Latency"),
    (r"\bthroughput\b", "Throughput"),
)

_METHODOLOGY_LEXICON: Sequence[Tuple[str, str]] = (
    (r"\btransfer learning\b", "Transfer Learning"),
    (r"\bfederated learning\b", "Federated Learning"),
    (r"\bself-supervised learning\b", "Self-Supervised Learning"),
    (r"\bsemi-supervised learning\b", "Semi-Supervised Learning"),
    (r"\bsupervised learning\b", "Supervised Learning"),
    (r"\bunsupervised learning\b", "Unsupervised Learning"),
    (r"\bfine-tuning\b|\bfine tuning\b", "Fine-Tuning"),
    (r"\bzero-shot\b", "Zero-Shot Learning"),
    (r"\bfew-shot\b", "Few-Shot Learning"),
    (r"\bretrieval-augmented generation\b|\brag\b", "Retrieval-Augmented Generation"),
    (r"\b(?:5|10|k)-fold (?:cross[- ])?validation\b", "K-Fold Cross-Validation"),
    (r"\bablation stud(?:y|ies)\b", "Ablation Study"),
    (r"\bcontrolled experiment(?:s)?\b", "Controlled Experiment"),
    (r"\brandomized controlled trial(?:s)?\b|\brct\b", "Randomized Controlled Trial"),
    (r"\bmeta-analysis\b", "Meta-Analysis"),
    (r"\bcase stud(?:y|ies)\b", "Case Study"),
    (r"\bspatiotemporal\b", "Spatiotemporal Modeling"),
    (r"\bmultimodal\b", "Multimodal Learning"),
    (r"\bcontrastive learning\b", "Contrastive Learning"),
    (r"\bensemble (?:learning|method|approach)\b", "Ensemble Modeling"),
    (r"\bbayesian (?:inference|optimization|modeling)\b", "Bayesian Modeling"),
    (r"\bsimulation\b", "Simulation"),
)

_DATASET_LEXICON: Sequence[Tuple[str, str]] = (
    (r"\bera5\b", "ERA5"),
    (r"\bnoaa\b", "NOAA"),
    (r"\bimagenet\b", "ImageNet"),
    (r"\bcifar-?100\b", "CIFAR-100"),
    (r"\bcifar-?10\b", "CIFAR-10"),
    (r"\bmnist\b", "MNIST"),
    (r"\bcoco\b", "COCO"),
    (r"\bglue\b", "GLUE"),
    (r"\bsquad\b", "SQuAD"),
    (r"\bmimic-(?:iii|iv)\b", "MIMIC"),
    (r"\bpubmed\b", "PubMed"),
    (r"\bwikitext\b", "WikiText"),
    (r"\bopenwebtext\b", "OpenWebText"),
    (r"\bphysionet\b", "PhysioNet"),
    (r"\bchembl\b", "ChEMBL"),
    (r"\bprotein data bank\b|\bpdb\b", "PDB"),
    (r"\bpenn treebank\b", "Penn Treebank"),
    (r"\bcityscapes\b", "Cityscapes"),
    (r"\bpascal voc\b", "PASCAL VOC"),
)

_TOPIC_LEXICON: Sequence[Tuple[str, str]] = (
    (r"\bclimate forecasting\b|\bweather forecasting\b|\bmeteorolog", "Climate Forecasting"),
    (r"\bnatural language processing\b|\bnlp\b", "Natural Language Processing"),
    (r"\bcomputer vision\b", "Computer Vision"),
    (r"\bmedical imaging\b|\bclinical\b|\bhealthcare\b|\bdiagnosis\b", "Healthcare & Medical AI"),
    (r"\btime[- ]series\b|\bforecasting\b", "Time-Series Forecasting"),
    (r"\banomaly detection\b", "Anomaly Detection"),
    (r"\brecommendation\b|\brecommender\b", "Recommender Systems"),
    (r"\bexplainab(?:le|ility)\b|\binterpretability\b", "Explainable AI"),
    (r"\bfairness\b|\bbias mitigation\b", "AI Fairness"),
    (r"\bprivacy\b|\bdifferential privacy\b", "Privacy-Preserving ML"),
    (r"\brobustness\b|\badversarial\b", "Robustness & Security"),
    (r"\bgraph learning\b|\bgraph neural network\b|\bknowledge graph\b", "Graph Representation Learning"),
    (r"\bdrug discovery\b|\bmolecular\b|\bprotein\b", "Computational Biology"),
    (r"\brobotics\b|\bautonomous\b", "Robotics & Autonomy"),
    (r"\benergy\b|\bsmart grid\b", "Energy Systems"),
    (r"\bfinanc(?:e|ial)\b", "Financial Modeling"),
    (r"\bretrieval\b|\bsemantic search\b", "Information Retrieval"),
)

# Captures generic mentions such as "UK Biobank dataset" or "CMIP6 benchmark"
_DATASET_PHRASE_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9_-]{2,}(?:\s+[A-Z0-9][A-Za-z0-9_-]*){0,2})\s+(?:dataset|corpus|benchmark)\b"
)
_DATASET_STOPWORDS = {
    "The", "This", "Our", "Their", "Each", "Both", "All", "Two", "Three",
    "Using", "Across", "Public", "Private", "Synthetic", "Real", "Existing",
    "Training", "Test", "Validation", "Benchmark", "Standard", "Target",
}

_PROBLEM_CUES = ("remains challenging", "problem", "challenge", "struggle", "fail to", "lack of", "difficult", "bottleneck")
_OBJECTIVE_CUES = ("we propose", "we investigate", "this study investigates", "our objective", "we aim", "we present", "we introduce", "goal of this", "this paper")
_LIMITATION_CUES = ("limitation", "limited to", "restricted to", "does not account", "constraint", "shortcoming", "drawback", "threat to validity", "small sample")
_FUTURE_CUES = ("future work", "should evaluate", "future research", "avenue for", "further investigation", "next step", "extend this", "remain open", "open problem")
_FINDING_CUES = (
    "achieved", "outperform", "underperform", "improves", "improved",
    "demonstrates", "shows that", "found that", "reduces", "reduced",
    "higher accuracy", "lower accuracy", "higher error", "lower error",
    "higher rmse", "lower rmse", "worse than", "degrades", "fails to",
)


def normalize_entity_name(name: str) -> str:
    """Canonical lowercase key used for deduplicating entities across papers."""
    return re.sub(r"\s+", " ", name.strip().lower())


def _dedupe_preserve_order(items: Iterable[str]) -> List[str]:
    seen: set[str] = set()
    result: List[str] = []
    for raw in items:
        clean = raw.strip()
        if not clean:
            continue
        key = normalize_entity_name(clean)
        if key not in seen:
            seen.add(key)
            result.append(clean)
    return result


def _split_sentences(text: str) -> List[str]:
    if not text:
        return []
    flat = re.sub(r"\s+", " ", text).strip()
    return [s.strip() for s in _SENTENCE_SPLIT_RE.split(flat) if len(s.strip()) >= 15]


def _match_lexicon(text: str, lexicon: Sequence[Tuple[str, str]]) -> List[str]:
    matches: List[str] = []
    for pattern, canonical in lexicon:
        if re.search(pattern, text, re.IGNORECASE):
            matches.append(canonical)
    return _dedupe_preserve_order(matches)


def _extract_datasets_heuristic(text: str) -> List[str]:
    found = _match_lexicon(text, _DATASET_LEXICON)
    for match in _DATASET_PHRASE_RE.finditer(text):
        candidate = match.group(1).strip()
        first_word = candidate.split()[0]
        if first_word in _DATASET_STOPWORDS or len(candidate) < 3:
            continue
        found.append(candidate)
    return _dedupe_preserve_order(found)[:20]


def _pick_sentences_by_cues(
    sections: Sequence[ExtractedSection],
    preferred_names: Sequence[str],
    cues: Sequence[str],
    limit: int = 3,
    fallback_first_sentence: bool = False,
    fallback_sections: Sequence[str] | None = None,
) -> List[str]:
    preferred = [s for s in sections if s.section_name in preferred_names]
    others = [s for s in sections if s.section_name not in preferred_names and s.section_name != "references"]

    picked: List[str] = []
    for pool in (preferred, others):
        for sec in pool:
            for sent in _split_sentences(sec.content):
                low = sent.lower()
                if any(cue in low for cue in cues):
                    picked.append(sent)
                    if len(picked) >= limit:
                        return _dedupe_preserve_order(picked)

    if not picked and fallback_first_sentence and preferred:
        allowed_names = fallback_sections if fallback_sections is not None else preferred_names
        # Respect priority order listed in allowed_names (e.g., results before abstract)
        fallback_pool = [s for s in preferred if s.section_name in allowed_names]
        by_priority = sorted(
            fallback_pool,
            key=lambda s: allowed_names.index(s.section_name),
        )
        for sec in by_priority:
            sents = _split_sentences(sec.content)
            if sents:
                picked.append(sents[0])
                break
    return _dedupe_preserve_order(picked)[:limit]


def _extract_with_heuristics(sections: Sequence[ExtractedSection], title: str | None) -> ExtractedSciencePayload:
    """Deterministic offline extraction using section routing and scientific lexicons."""
    non_ref_sections = [s for s in sections if s.section_name != "references"]
    full_text = "\n\n".join(filter(None, [title, *(s.content for s in non_ref_sections)]))

    problem_sents = _pick_sentences_by_cues(
        non_ref_sections,
        ("introduction", "abstract", "header"),
        _PROBLEM_CUES,
        limit=2,
    )
    objective_sents = _pick_sentences_by_cues(
        non_ref_sections,
        ("abstract", "introduction"),
        _OBJECTIVE_CUES,
        limit=2,
        fallback_first_sentence=True,
    )
    method_sents = _pick_sentences_by_cues(
        non_ref_sections,
        ("methodology",),
        ("we ", "model", "network", "framework", "train", "construct", "method", "algorithm"),
        limit=3,
        fallback_first_sentence=True,
    )
    setup_sents = _pick_sentences_by_cues(
        non_ref_sections,
        ("experiments",),
        ("dataset", "validation", "executed", "trained", "batch", "epoch", "split", "baseline", "metric"),
        limit=3,
        fallback_first_sentence=True,
    )
    result_sents = _pick_sentences_by_cues(
        non_ref_sections,
        ("results", "conclusion", "abstract"),
        _FINDING_CUES,
        limit=3,
        fallback_first_sentence=True,
    )
    limitation_sents = _pick_sentences_by_cues(
        non_ref_sections,
        ("limitations", "discussion", "conclusion"),
        _LIMITATION_CUES,
        limit=3,
        fallback_first_sentence=True,
        fallback_sections=("limitations",),
    )
    future_sents = _pick_sentences_by_cues(
        non_ref_sections,
        ("future_work", "conclusion", "discussion"),
        _FUTURE_CUES,
        limit=3,
        fallback_first_sentence=True,
        fallback_sections=("future_work",),
    )

    return ExtractedSciencePayload(
        research_problem=" ".join(problem_sents) if problem_sents else None,
        research_objective=" ".join(objective_sents) if objective_sents else None,
        methodology=" ".join(method_sents) if method_sents else None,
        methodologies=_match_lexicon(full_text, _METHODOLOGY_LEXICON),
        algorithms=_match_lexicon(full_text, _ALGORITHM_LEXICON),
        datasets=_extract_datasets_heuristic(full_text),
        experimental_setup=" ".join(setup_sents) if setup_sents else None,
        evaluation_metrics=_match_lexicon(full_text, _METRIC_LEXICON),
        results_summary=" ".join(result_sents) if result_sents else None,
        key_findings=result_sents,
        limitations=limitation_sents,
        future_directions=future_sents,
        topics=_match_lexicon(full_text, _TOPIC_LEXICON),
    )


def _extract_with_llm(paper: ResearchPaper, sections: Sequence[ExtractedSection]) -> ExtractedSciencePayload | None:
    """Attempt structured JSON extraction via the configured LLM provider."""
    non_ref = [s for s in sections if s.section_name != "references"]
    joined = "\n\n".join(f"[{s.section_name.upper()} | page {s.page_start}]\n{s.content}" for s in non_ref)
    if not joined.strip():
        return None

    schema_hint = json.dumps(ExtractedSciencePayload.model_json_schema(), indent=2)
    doc_block = wrap_untrusted_document(paper.id, joined)
    prompt = (
        "Extract structured scientific information strictly stated in the document below.\n"
        "Return JSON matching this schema exactly:\n"
        f"{schema_hint}\n\n"
        f"{doc_block}"
    )
    return invoke_structured_llm(prompt, ExtractedSciencePayload)


def _get_or_create_entity(db: Session, model_cls: Type[EntityT], raw_name: str) -> EntityT | None:
    cleaned = raw_name.strip()[:190]
    if not cleaned:
        return None
    norm = normalize_entity_name(cleaned)
    stmt = select(model_cls).where(model_cls.normalized_name == norm)
    existing = db.execute(stmt).scalar_one_or_none()
    if existing is not None:
        return existing
    try:
        with db.begin_nested():
            entity = model_cls(name=cleaned, normalized_name=norm)
            db.add(entity)
            db.flush()
        return entity
    except IntegrityError:
        return db.execute(stmt).scalar_one_or_none()


def _find_best_section_for_claim(
    sections: Sequence[ExtractedSection],
    claim: str,
    preferred_sections: Sequence[str] = (),
) -> ExtractedSection | None:
    """Locate the section whose text best anchors a claim or term for page traceability."""
    claim_low = claim.strip().lower()
    if not claim_low:
        return None

    # First check exact substring match in preferred sections, then all sections
    pools = (
        [s for s in sections if s.section_name in preferred_sections],
        [s for s in sections if s.section_name not in preferred_sections],
    )
    for pool in pools:
        for sec in pool:
            if claim_low in sec.content.lower():
                return sec

    # Fall back to token overlap score
    tokens = {tok for tok in re.findall(r"[a-z0-9]{4,}", claim_low)}
    if not tokens:
        return None
    best_sec: ExtractedSection | None = None
    best_score = 0
    for sec in sections:
        if sec.section_name == "references":
            continue
        sec_low = sec.content.lower()
        score = sum(1 for tok in tokens if tok in sec_low)
        if score > best_score:
            best_score = score
            best_sec = sec
    return best_sec if best_score > 0 else None


def _excerpt_around(content: str, needle: str, max_len: int = 380) -> str:
    """Return a clean verbatim passage from content containing needle if present."""
    clean = re.sub(r"\s+", " ", content).strip()
    if len(clean) <= max_len:
        return clean
    idx = clean.lower().find(needle.strip().lower()[:60])
    if idx == -1:
        return clean[:max_len].rstrip() + "..."
    start = max(0, idx - 80)
    end = min(len(clean), start + max_len)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def _build_evidence_items(
    paper: ResearchPaper,
    sections: Sequence[ExtractedSection],
    payload: ExtractedSciencePayload,
    mode: ExtractionMode,
) -> List[Evidence]:
    """Create page-referenced Evidence rows linking extracted facts back to source text."""
    evidence_rows: List[Evidence] = []
    seen_keys: set[Tuple[str, str]] = set()
    base_conf = ConfidenceLevel.HIGH if mode == ExtractionMode.LLM else ConfidenceLevel.MEDIUM

    def add_item(
        field_name: str,
        claim: str,
        preferred_sections: Sequence[str],
    ) -> None:
        short_claim = claim.strip()
        if not short_claim:
            return
        dedupe_key = (field_name, normalize_entity_name(short_claim)[:120])
        if dedupe_key in seen_keys:
            return
        sec = _find_best_section_for_claim(sections, short_claim, preferred_sections)
        if sec is None:
            return
        seen_keys.add(dedupe_key)
        evidence_rows.append(
            Evidence(
                paper_id=paper.id,
                section_id=sec.id,
                field_name=field_name,
                claim=short_claim[:600],
                passage=_excerpt_around(sec.content, short_claim),
                page_number=sec.page_start,
                epistemic_type=EpistemicType.EXTRACTED_FACT,
                confidence=base_conf,
            )
        )

    if paper.abstract:
        add_item("abstract", paper.abstract[:300], ("abstract",))
    if payload.research_problem:
        add_item("research_problem", payload.research_problem, ("introduction", "abstract"))
    if payload.research_objective:
        add_item("research_objective", payload.research_objective, ("abstract", "introduction"))
    if payload.methodology:
        add_item("methodology", payload.methodology, ("methodology",))
    if payload.experimental_setup:
        add_item("experimental_setup", payload.experimental_setup, ("experiments",))
    for item in payload.algorithms[:8]:
        add_item("algorithm", item, ("methodology", "experiments", "abstract"))
    for item in payload.datasets[:8]:
        add_item("dataset", item, ("experiments", "methodology", "abstract"))
    for item in payload.evaluation_metrics[:8]:
        add_item("evaluation_metric", item, ("experiments", "results"))
    for item in payload.key_findings[:5]:
        add_item("key_finding", item, ("results", "conclusion", "abstract"))
    for item in payload.limitations[:5]:
        add_item("limitation", item, ("limitations", "discussion", "conclusion"))
    for item in payload.future_directions[:5]:
        add_item("future_direction", item, ("future_work", "conclusion", "discussion"))

    return evidence_rows


def _compute_missing_fields(payload: ExtractedSciencePayload) -> List[str]:
    checks: Sequence[Tuple[str, bool]] = (
        ("research_problem", bool(payload.research_problem)),
        ("research_objective", bool(payload.research_objective)),
        ("methodology", bool(payload.methodology or payload.methodologies)),
        ("algorithms", bool(payload.algorithms)),
        ("datasets", bool(payload.datasets)),
        ("experimental_setup", bool(payload.experimental_setup)),
        ("evaluation_metrics", bool(payload.evaluation_metrics)),
        ("results_summary", bool(payload.results_summary or payload.key_findings)),
        ("limitations", bool(payload.limitations)),
        ("future_directions", bool(payload.future_directions)),
    )
    return [name for name, present in checks if not present]


def analyze_paper_science(db: Session, paper: ResearchPaper) -> ResearchPaper:
    """Run scientific extraction, entity normalization, Research DNA, and evidence mapping."""
    sections = list(paper.sections)
    if not sections:
        logger.warning("Skipping scientific extraction for paper_id=%s: no sections extracted.", paper.id)
        return paper

    paper.status = ProcessingStatus.EXTRACTING_SCIENCE
    paper.progress_pct = 75
    paper.status_message = "Extracting scientific concepts, methods, datasets, and findings."
    db.commit()

    llm_payload = _extract_with_llm(paper, sections)
    if llm_payload is not None:
        payload = llm_payload
        mode = ExtractionMode.LLM
    else:
        payload = _extract_with_heuristics(sections, paper.title)
        mode = ExtractionMode.HEURISTIC

    paper.status = ProcessingStatus.BUILDING_DNA
    paper.progress_pct = 88
    paper.status_message = f"Building Research DNA fingerprint ({mode.value} mode)."
    db.commit()

    # Upsert normalized entity relationships
    paper.methodologies.clear()
    paper.datasets.clear()
    paper.algorithms.clear()
    paper.topics.clear()
    db.flush()

    for name in _dedupe_preserve_order(payload.methodologies):
        ent = _get_or_create_entity(db, Methodology, name)
        if ent is not None:
            paper.methodologies.append(ent)

    for name in _dedupe_preserve_order(payload.datasets):
        ent = _get_or_create_entity(db, Dataset, name)
        if ent is not None:
            paper.datasets.append(ent)

    for name in _dedupe_preserve_order(payload.algorithms):
        ent = _get_or_create_entity(db, Algorithm, name)
        if ent is not None:
            paper.algorithms.append(ent)

    for name in _dedupe_preserve_order(payload.topics):
        ent = _get_or_create_entity(db, ResearchTopic, name)
        if ent is not None:
            paper.topics.append(ent)

    missing_fields = _compute_missing_fields(payload)

    dna = paper.dna
    if dna is None:
        dna = ResearchDNA(paper_id=paper.id)
        db.add(dna)

    dna.research_problem = payload.research_problem
    dna.research_objective = payload.research_objective
    dna.methodology = payload.methodology
    dna.algorithms = _dedupe_preserve_order(payload.algorithms)
    dna.datasets = _dedupe_preserve_order(payload.datasets)
    dna.experimental_setup = payload.experimental_setup
    dna.evaluation_metrics = _dedupe_preserve_order(payload.evaluation_metrics)
    dna.results_summary = payload.results_summary
    dna.key_findings = _dedupe_preserve_order(payload.key_findings)
    dna.limitations = _dedupe_preserve_order(payload.limitations)
    dna.future_directions = _dedupe_preserve_order(payload.future_directions)
    dna.missing_fields = missing_fields
    dna.extraction_mode = mode

    paper.status = ProcessingStatus.MAPPING_EVIDENCE
    paper.progress_pct = 95
    paper.status_message = "Linking extracted facts to source passages and page numbers."
    db.flush()

    # Replace extracted_fact evidence items idempotently for this paper
    paper.evidence_items.clear()
    db.flush()
    for ev in _build_evidence_items(paper, sections, payload, mode):
        paper.evidence_items.append(ev)

    paper.extraction_mode = mode
    paper.status = ProcessingStatus.COMPLETED
    paper.progress_pct = 100
    paper.status_message = (
        f"Research DNA built via {mode.value} extraction "
        f"({len(paper.evidence_items)} evidence passage(s), {len(missing_fields)} missing field(s))."
    )
    paper.error_message = None
    db.commit()
    db.refresh(paper)
    return paper
