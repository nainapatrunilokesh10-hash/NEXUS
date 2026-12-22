"""Demo corpus loader and exportable research report service."""

import hashlib
import json
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ProcessingStatus
from app.models.intelligence import Evidence, ResearchOpportunity, ResearchSuggestion
from app.models.paper import ExtractedSection, ResearchPaper
from app.services.embedding_service import compute_and_store_embeddings
from app.services.extraction_service import analyze_paper_science
from app.services.opportunity_service import discover_corpus_opportunities
from app.services.suggestions_service import generate_research_suggestions

_DEMO_PAPERS: List[Dict[str, Any]] = [
    {
        "filename": "demo_graph_climate_2024.pdf",
        "title": "Spatiotemporal Graph Attention Networks for Regional Climate Forecasting",
        "authors": ["Elena Martinez", "Arjun Nair"],
        "publication_year": 2024,
        "abstract": (
            "We investigate a spatiotemporal Graph Attention Network for regional temperature "
            "and precipitation forecasting evaluated on the ERA5 and NOAA datasets. "
            "Our model achieved lower RMSE compared with LSTM baselines."
        ),
        "sections": [
            (
                "abstract",
                1,
                "We investigate a spatiotemporal Graph Attention Network for regional temperature "
                "and precipitation forecasting evaluated on the ERA5 and NOAA datasets. "
                "Our model achieved RMSE of 1.42 compared with 1.89 for the LSTM baseline.",
            ),
            (
                "introduction",
                1,
                "Accurate regional climate forecasting remains challenging under extreme weather "
                "events. Prior statistical baselines fail to capture multi-scale spatial dependencies.",
            ),
            (
                "methodology",
                2,
                "We construct a spatiotemporal Graph Attention Network trained with Huber loss and "
                "5-fold cross-validation using Transfer Learning across coastal stations.",
            ),
            (
                "experiments",
                2,
                "Experiments were executed on ERA5 and NOAA station datasets with RMSE and MAE metrics.",
            ),
            (
                "results",
                3,
                "The Graph Attention Network outperforms LSTM baselines on ERA5 with lower RMSE and higher accuracy.",
            ),
            (
                "limitations",
                3,
                "Evaluation was limited to temperate regions with sparse sensor coverage in tropical zones.",
            ),
            (
                "future_work",
                4,
                "Future work should evaluate transfer learning and domain adaptation across sparse tropical regions.",
            ),
        ],
    },
    {
        "filename": "demo_extreme_weather_stress_2025.pdf",
        "title": "Stress Testing Graph Neural Networks Under Extreme Climate Anomalies",
        "authors": ["Marcus Chen", "Priya Patel"],
        "publication_year": 2025,
        "abstract": (
            "We evaluate Graph Neural Network robustness on ERA5 extreme climate anomalies. "
            "Under rare heatwaves, performance degrades with higher RMSE than simpler baselines."
        ),
        "sections": [
            (
                "abstract",
                1,
                "We evaluate Graph Neural Network robustness on ERA5 extreme climate anomalies. "
                "Results show performance degrades under rare heatwave regimes.",
            ),
            (
                "methodology",
                1,
                "We run controlled experiments and ablation studies comparing Graph Neural Network, "
                "Transformer, and LSTM architectures under distribution shift.",
            ),
            (
                "experiments",
                2,
                "Models were evaluated on ERA5 reanalysis benchmarks using RMSE, MAE, and Latency.",
            ),
            (
                "results",
                2,
                "The Graph Neural Network underperforms LSTM during extreme anomalies with higher RMSE.",
            ),
            (
                "limitations",
                3,
                "Evaluation was constrained by sparse regional sensor coverage in tropical zones.",
            ),
            (
                "future_work",
                3,
                "Future research should investigate tropical domain adaptation and uncertainty calibration.",
            ),
        ],
    },
    {
        "filename": "demo_biomedical_bert_2024.pdf",
        "title": "Fine-Tuning BERT for Clinical Question Answering on PubMed",
        "authors": ["Hannah Okafor", "David Kim"],
        "publication_year": 2024,
        "abstract": (
            "We fine-tune BERT transformers for clinical question answering on PubMed and MIMIC-IV "
            "datasets, improving F1-Score and AUC-ROC over baseline classifiers."
        ),
        "sections": [
            (
                "abstract",
                1,
                "We apply Fine-Tuning to BERT for healthcare diagnosis and clinical retrieval on PubMed datasets.",
            ),
            (
                "introduction",
                1,
                "Automated clinical information retrieval remains difficult due to domain jargon and small sample sizes.",
            ),
            (
                "methodology",
                2,
                "We use Transfer Learning and Fine-Tuning with BERT and Retrieval-Augmented Generation.",
            ),
            (
                "experiments",
                2,
                "Experiments evaluated PubMed and MIMIC-IV datasets using F1-Score, Precision, Recall, and AUC-ROC.",
            ),
            (
                "results",
                3,
                "Fine-tuning BERT improves F1-Score on PubMed benchmarks and achieves higher accuracy than baselines.",
            ),
            (
                "limitations",
                3,
                "Results are restricted to English clinical notes with limited demographic diversity.",
            ),
            (
                "future_work",
                4,
                "Future work should explore multilingual robustness and privacy-preserving federated learning.",
            ),
        ],
    },
]


def load_demo_corpus(db: Session, user_id: int) -> Dict[str, Any]:
    """Insert 3 sample scientific papers (idempotently), analyze DNA, graph, and hypotheses."""
    created_ids: List[int] = []
    skipped_count = 0

    for spec in _DEMO_PAPERS:
        digest = hashlib.sha256(f"nexus-demo:{user_id}:{spec['filename']}".encode("utf-8")).hexdigest()
        existing = db.execute(
            select(ResearchPaper).where(
                ResearchPaper.user_id == user_id,
                ResearchPaper.sha256_hash == digest,
            )
        ).scalar_one_or_none()
        if existing is not None:
            skipped_count += 1
            continue

        total_chars = sum(len(text) for _name, _page, text in spec["sections"])
        paper = ResearchPaper(
            user_id=user_id,
            original_filename=spec["filename"],
            storage_key=f"demo-{user_id}-{spec['filename']}",
            sha256_hash=digest,
            file_size_bytes=total_chars * 2,
            page_count=max(page for _name, page, _text in spec["sections"]),
            is_demo=True,
            title=spec["title"],
            authors=spec["authors"],
            publication_year=spec["publication_year"],
            abstract=spec["abstract"],
            status=ProcessingStatus.COMPLETED,
            progress_pct=100,
            status_message="Demo paper loaded and ready for analysis.",
        )
        for idx, (sec_name, page, text) in enumerate(spec["sections"]):
            paper.sections.append(
                ExtractedSection(
                    section_name=sec_name,
                    content=text,
                    page_start=page,
                    page_end=page,
                    sequence_index=idx,
                    char_count=len(text),
                )
            )
        db.add(paper)
        db.commit()
        db.refresh(paper)

        analyze_paper_science(db, paper)
        created_ids.append(paper.id)

    # Run full downstream intelligence pipeline when papers exist
    all_papers = db.execute(
        select(ResearchPaper).where(ResearchPaper.user_id == user_id)
    ).scalars().all()
    if all_papers:
        compute_and_store_embeddings(db, user_id)
        discover_corpus_opportunities(db, user_id)
        generate_research_suggestions(db, user_id)

    return {
        "created_count": len(created_ids),
        "skipped_count": skipped_count,
        "paper_ids": created_ids,
        "message": (
            f"Loaded {len(created_ids)} demo paper(s) ({skipped_count} already present) "
            "and ran DNA, similarity, opportunities, and hypothesis generation."
        ),
    }


def build_json_report(db: Session, user_id: int) -> Dict[str, Any]:
    """Assemble a complete JSON export of the user's NEXUS research corpus."""
    papers = list(
        db.execute(
            select(ResearchPaper)
            .where(ResearchPaper.user_id == user_id)
            .order_by(ResearchPaper.id.asc())
        ).scalars().all()
    )
    opportunities = list(
        db.execute(
            select(ResearchOpportunity)
            .where(ResearchOpportunity.user_id == user_id)
            .order_by(ResearchOpportunity.id.asc())
        ).scalars().all()
    )
    suggestions = list(
        db.execute(
            select(ResearchSuggestion)
            .where(ResearchSuggestion.user_id == user_id)
            .order_by(ResearchSuggestion.id.asc())
        ).scalars().all()
    )
    evidence = list(
        db.execute(
            select(Evidence)
            .join(ResearchPaper, Evidence.paper_id == ResearchPaper.id)
            .where(ResearchPaper.user_id == user_id)
            .order_by(Evidence.paper_id.asc(), Evidence.id.asc())
        ).scalars().all()
    )

    return {
        "summary": {
            "total_papers": len(papers),
            "total_evidence": len(evidence),
            "total_opportunities": len(opportunities),
            "total_suggestions": len(suggestions),
        },
        "papers": [
            {
                "id": p.id,
                "title": p.title or p.original_filename,
                "filename": p.original_filename,
                "authors": list(p.authors),
                "publication_year": p.publication_year,
                "page_count": p.page_count,
                "is_demo": p.is_demo,
                "extraction_mode": p.extraction_mode.value if p.extraction_mode else None,
                "dna": (
                    {
                        "research_problem": p.dna.research_problem,
                        "research_objective": p.dna.research_objective,
                        "methodology": p.dna.methodology,
                        "algorithms": list(p.dna.algorithms),
                        "datasets": list(p.dna.datasets),
                        "evaluation_metrics": list(p.dna.evaluation_metrics),
                        "key_findings": list(p.dna.key_findings),
                        "limitations": list(p.dna.limitations),
                        "future_directions": list(p.dna.future_directions),
                    }
                    if p.dna
                    else None
                ),
            }
            for p in papers
        ],
        "opportunities": [
            {
                "title": o.title,
                "category": o.category,
                "reason": o.reason_for_identification,
                "suggested_direction": o.suggested_direction,
                "confidence": o.confidence.value,
                "epistemic_type": o.epistemic_type.value,
            }
            for o in opportunities
        ],
        "suggestions": [
            {
                "title": s.title,
                "type": s.suggestion_type,
                "research_question": s.research_question,
                "rationale": s.rationale,
                "proposed_methods": list(s.proposed_methods),
                "proposed_datasets": list(s.proposed_datasets),
                "requires_human_validation": s.requires_human_validation,
                "epistemic_type": s.epistemic_type.value,
            }
            for s in suggestions
        ],
        "evidence_count": len(evidence),
    }


def build_markdown_report(db: Session, user_id: int) -> str:
    """Render a concise Markdown research report from the user's corpus."""
    report = build_json_report(db, user_id)
    s = report["summary"]
    lines: List[str] = [
        "# NEXUS Research Intelligence Report",
        "",
        f"- **Papers Analyzed:** {s['total_papers']}",
        f"- **Evidence Passages:** {s['total_evidence']}",
        f"- **Opportunities Identified:** {s['total_opportunities']}",
        f"- **Future Research Hypotheses:** {s['total_suggestions']}",
        "",
        "## Papers & Research DNA",
        "",
    ]
    for p in report["papers"]:
        lines.append(f"### {p['title']} ({p['publication_year'] or 'Year N/A'})")
        if p["authors"]:
            lines.append(f"**Authors:** {', '.join(p['authors'])}")
        dna = p["dna"]
        if dna:
            if dna["algorithms"]:
                lines.append(f"- **Algorithms:** {', '.join(dna['algorithms'])}")
            if dna["datasets"]:
                lines.append(f"- **Datasets:** {', '.join(dna['datasets'])}")
            if dna["evaluation_metrics"]:
                lines.append(f"- **Metrics:** {', '.join(dna['evaluation_metrics'])}")
            if dna["limitations"]:
                lines.append(f"- **Limitations:** {'; '.join(dna['limitations'][:3])}")
            if dna["future_directions"]:
                lines.append(f"- **Future Directions:** {'; '.join(dna['future_directions'][:3])}")
        lines.append("")

    lines.append("## Corpus-Scoped Opportunities")
    lines.append("")
    if not report["opportunities"]:
        lines.append("_No opportunities generated yet._")
    for o in report["opportunities"]:
        lines.append(f"- **{o['title']}** (`{o['category']}`, confidence: `{o['confidence']}`): {o['reason']}")
        lines.append(f"  - Direction: {o['suggested_direction']}")
    lines.append("")

    lines.append("## Future Research Hypotheses")
    lines.append("")
    if not report["suggestions"]:
        lines.append("_No hypotheses generated yet._")
    for sug in report["suggestions"]:
        lines.append(f"- **{sug['title']}** (`{sug['epistemic_type']}`)")
        lines.append(f"  - Question: {sug['research_question']}")
        lines.append(f"  - Rationale: {sug['rationale']}")
    lines.append("")
    lines.append("---")
    lines.append("_Generated strictly from the uploaded NEXUS paper collection._")
    return "\n".join(lines)


def serialize_json_report(db: Session, user_id: int) -> str:
    return json.dumps(build_json_report(db, user_id), indent=2)
