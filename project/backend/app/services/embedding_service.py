"""Semantic embeddings, clustering, similarity relationships, and section search.

Uses Sentence-Transformers (+ optional FAISS) when installed; otherwise falls back cleanly
to deterministic scikit-learn TF-IDF vectors with L2-normalized cosine similarity.
"""

import importlib.util
import logging
import re
from typing import Dict, List, Sequence, Tuple

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.enums import EpistemicType, ProcessingStatus, RelationshipType
from app.models.intelligence import PaperRelationship
from app.models.paper import ExtractedSection, ResearchPaper
from app.schemas.comparison import (
    EmbeddingRunResponse,
    PaperSimilarityPair,
    SemanticSearchResult,
    TopicCluster,
)

logger = logging.getLogger(__name__)

_SENTENCE_MODEL_CACHE: dict[str, object] = {}


def detect_embedding_backend() -> str:
    """Return active embedding backend identifier based on installed libraries."""
    has_st = importlib.util.find_spec("sentence_transformers") is not None
    has_faiss = importlib.util.find_spec("faiss") is not None
    if has_st and has_faiss:
        return "sentence_transformers+faiss"
    if has_st:
        return "sentence_transformers"
    return "tfidf_cosine"


def _paper_text_for_embedding(paper: ResearchPaper) -> str:
    parts: List[str] = []
    if paper.title:
        parts.append(paper.title)
    if paper.abstract:
        parts.append(paper.abstract)
    if paper.dna:
        for text_val in (
            paper.dna.research_problem,
            paper.dna.research_objective,
            paper.dna.methodology,
            paper.dna.results_summary,
        ):
            if text_val:
                parts.append(text_val)
        parts.extend(paper.dna.algorithms)
        parts.extend(paper.dna.datasets)
        parts.extend(paper.dna.key_findings)
        parts.extend(paper.dna.limitations)
    for sec in paper.sections:
        if sec.section_name != "references":
            parts.append(sec.content[:1500])
    combined = " ".join(parts).strip()
    return combined or paper.original_filename


def _display_title(paper: ResearchPaper) -> str:
    return paper.title or paper.original_filename


def _encode_texts(texts: Sequence[str]) -> Tuple[np.ndarray, List[str], str]:
    """Encode texts into L2-normalized dense vectors; returns (matrix, vocab, backend)."""
    if not texts:
        return np.zeros((0, 0), dtype=np.float32), [], detect_embedding_backend()

    backend = detect_embedding_backend()
    if backend.startswith("sentence_transformers"):
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

            model_name = get_settings().EMBEDDING_MODEL
            model = _SENTENCE_MODEL_CACHE.get(model_name)
            if model is None:
                model = SentenceTransformer(model_name)
                _SENTENCE_MODEL_CACHE[model_name] = model
            vectors = model.encode(list(texts), normalize_embeddings=True)  # type: ignore[attr-defined]
            return np.asarray(vectors, dtype=np.float32), [], backend
        except Exception as exc:
            logger.warning("SentenceTransformer failed (%s); falling back to TF-IDF.", exc)

    vectorizer = TfidfVectorizer(
        stop_words="english",
        ngram_range=(1, 2),
        max_features=512,
        sublinear_tf=True,
    )
    matrix = vectorizer.fit_transform(texts).toarray().astype(np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    normalized = matrix / norms
    vocab = list(vectorizer.get_feature_names_out())
    return normalized, vocab, "tfidf_cosine"


def _compute_similarity_matrix(vectors: np.ndarray) -> np.ndarray:
    if vectors.shape[0] == 0:
        return np.zeros((0, 0), dtype=np.float32)
    sim = cosine_similarity(vectors)
    sim = np.clip(sim, 0.0, 1.0)
    np.fill_diagonal(sim, 1.0)
    return sim


def _shared_entities(a: ResearchPaper, b: ResearchPaper) -> Tuple[List[str], List[RelationshipType]]:
    """Return shared normalized entity labels and applicable relationship types."""
    shared: List[str] = []
    rel_types: List[RelationshipType] = []

    checks = (
        ({m.name for m in a.methodologies} & {m.name for m in b.methodologies}, RelationshipType.SHARES_METHOD),
        ({d.name for d in a.datasets} & {d.name for d in b.datasets}, RelationshipType.SHARES_DATASET),
        ({al.name for al in a.algorithms} & {al.name for al in b.algorithms}, RelationshipType.SHARES_ALGORITHM),
        ({t.name for t in a.topics} & {t.name for t in b.topics}, RelationshipType.SHARES_TOPIC),
    )
    for overlap, rel_type in checks:
        if overlap:
            rel_types.append(rel_type)
            shared.extend(sorted(overlap))
    return shared, rel_types


def compute_and_store_embeddings(
    db: Session,
    user_id: int,
    paper_ids: Sequence[int] | None = None,
) -> Tuple[EmbeddingRunResponse, List[ResearchPaper], np.ndarray, np.ndarray, List[str]]:
    """Compute embeddings for user papers, persist vectors, and rebuild PaperRelationships."""
    stmt = select(ResearchPaper).where(ResearchPaper.user_id == user_id).order_by(ResearchPaper.id.asc())
    if paper_ids:
        stmt = stmt.where(ResearchPaper.id.in_(list(paper_ids)))
    papers = list(db.execute(stmt).scalars().all())
    if not papers:
        return (
            EmbeddingRunResponse(
                backend=detect_embedding_backend(),
                papers_embedded=0,
                relationships_created=0,
                vector_dimension=0,
                paper_ids=[],
            ),
            [],
            np.zeros((0, 0), dtype=np.float32),
            np.zeros((0, 0), dtype=np.float32),
            [],
        )

    texts = [_paper_text_for_embedding(p) for p in papers]
    vectors, vocab, backend = _encode_texts(texts)

    for paper, vec in zip(papers, vectors):
        paper.embedding_json = [round(float(x), 6) for x in vec.tolist()]
        if paper.status not in (ProcessingStatus.FAILED,):
            paper.status = ProcessingStatus.COMPLETED
            paper.progress_pct = 100
    db.flush()

    # Replace pairwise semantic/entity relationships cleanly for the scoped papers
    scoped_ids = [p.id for p in papers]
    db.execute(
        delete(PaperRelationship).where(
            PaperRelationship.source_paper_id.in_(scoped_ids),
            PaperRelationship.target_paper_id.in_(scoped_ids),
            PaperRelationship.relationship_type != RelationshipType.CONTRADICTS,
        )
    )
    db.flush()

    sim_matrix = _compute_similarity_matrix(vectors)
    relationships_created = 0

    for i in range(len(papers)):
        for j in range(i + 1, len(papers)):
            p_a = papers[i]
            p_b = papers[j]
            score = round(float(sim_matrix[i, j]), 4)
            shared, rel_types = _shared_entities(p_a, p_b)

            if score >= 0.10:
                db.add(
                    PaperRelationship(
                        source_paper_id=p_a.id,
                        target_paper_id=p_b.id,
                        relationship_type=RelationshipType.SIMILAR_TO,
                        score=score,
                        rationale=(
                            f"Semantic cosine similarity of {score:.2f} via {backend}"
                            + (f"; shared: {', '.join(shared[:6])}." if shared else ".")
                        ),
                        shared_entities=shared,
                        epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
                    )
                )
                relationships_created += 1

            for rel_type in rel_types:
                db.add(
                    PaperRelationship(
                        source_paper_id=p_a.id,
                        target_paper_id=p_b.id,
                        relationship_type=rel_type,
                        score=score,
                        rationale=f"Papers share scientific concept(s) under {rel_type.value}: {', '.join(shared[:6])}.",
                        shared_entities=shared,
                        epistemic_type=EpistemicType.CROSS_PAPER_PATTERN,
                    )
                )
                relationships_created += 1

    db.commit()
    return (
        EmbeddingRunResponse(
            backend=backend,
            papers_embedded=len(papers),
            relationships_created=relationships_created,
            vector_dimension=int(vectors.shape[1]) if vectors.ndim == 2 else 0,
            paper_ids=scoped_ids,
        ),
        papers,
        vectors,
        sim_matrix,
        vocab,
    )


def build_topic_clusters(
    papers: Sequence[ResearchPaper],
    vectors: np.ndarray,
    vocab: List[str],
) -> List[TopicCluster]:
    """Cluster papers into interpretable topic groups using K-Means on normalized vectors."""
    n = len(papers)
    if n == 0:
        return []
    if n < 3:
        top_terms = _top_terms_for_indices(vectors, vocab, list(range(n)))
        return [
            TopicCluster(
                cluster_id=0,
                label=" / ".join(top_terms[:3]) if top_terms else "Primary Corpus Group",
                top_terms=top_terms,
                paper_ids=[p.id for p in papers],
                paper_titles=[_display_title(p) for p in papers],
            )
        ]

    unique_rows = int(np.unique(np.round(vectors, 6), axis=0).shape[0])
    k = min(max(2, int(round(np.sqrt(n)))), unique_rows, 6)
    if k < 2:
        top_terms = _top_terms_for_indices(vectors, vocab, list(range(n)))
        return [
            TopicCluster(
                cluster_id=0,
                label=" / ".join(top_terms[:3]) if top_terms else "Primary Corpus Group",
                top_terms=top_terms,
                paper_ids=[p.id for p in papers],
                paper_titles=[_display_title(p) for p in papers],
            )
        ]
    kmeans = KMeans(n_clusters=k, random_state=42, n_init="auto")
    labels = kmeans.fit_predict(vectors)

    grouped: Dict[int, List[int]] = {}
    for idx, label in enumerate(labels):
        grouped.setdefault(int(label), []).append(idx)

    clusters: List[TopicCluster] = []
    for cid, indices in sorted(grouped.items()):
        top_terms = _top_terms_for_indices(vectors, vocab, indices)
        # Prefer explicit topic names when available
        topic_counts: Dict[str, int] = {}
        for idx in indices:
            for topic in papers[idx].topics:
                topic_counts[topic.name] = topic_counts.get(topic.name, 0) + 1
        top_topics = [name for name, _ in sorted(topic_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
        label = " & ".join(top_topics[:2]) if top_topics else (" / ".join(top_terms[:3]) if top_terms else f"Cluster {cid + 1}")
        clusters.append(
            TopicCluster(
                cluster_id=cid,
                label=label,
                top_terms=top_terms or top_topics,
                paper_ids=[papers[i].id for i in indices],
                paper_titles=[_display_title(papers[i]) for i in indices],
            )
        )
    return clusters


def _top_terms_for_indices(vectors: np.ndarray, vocab: List[str], indices: List[int], limit: int = 5) -> List[str]:
    if not vocab or vectors.shape[0] == 0 or not indices:
        return []
    centroid = vectors[indices].mean(axis=0)
    top_idx = np.argsort(centroid)[::-1][:limit]
    return [vocab[int(i)] for i in top_idx if centroid[int(i)] > 0]


def build_similarity_pairs(
    papers: Sequence[ResearchPaper],
    sim_matrix: np.ndarray,
    limit: int = 20,
) -> List[PaperSimilarityPair]:
    """Return top-ranked pairwise paper similarity entries."""
    pairs: List[PaperSimilarityPair] = []
    for i in range(len(papers)):
        for j in range(i + 1, len(papers)):
            p_a, p_b = papers[i], papers[j]
            shared, _ = _shared_entities(p_a, p_b)
            score = round(float(sim_matrix[i, j]), 4)
            pairs.append(
                PaperSimilarityPair(
                    source_paper_id=p_a.id,
                    target_paper_id=p_b.id,
                    source_title=_display_title(p_a),
                    target_title=_display_title(p_b),
                    similarity_score=score,
                    shared_entities=shared,
                    relationship_type=RelationshipType.SIMILAR_TO,
                )
            )
    pairs.sort(key=lambda item: item.similarity_score, reverse=True)
    return pairs[:limit]


def _make_snippet(content: str, query: str, max_len: int = 320) -> str:
    clean = re.sub(r"\s+", " ", content).strip()
    if len(clean) <= max_len:
        return clean
    tokens = [t for t in re.findall(r"[a-z0-9]{3,}", query.lower())]
    best_pos = 0
    for tok in tokens:
        pos = clean.lower().find(tok)
        if pos != -1:
            best_pos = pos
            break
    start = max(0, best_pos - 70)
    end = min(len(clean), start + max_len)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def semantic_search_sections(
    db: Session,
    user_id: int,
    query: str,
    top_k: int = 10,
) -> Tuple[str, List[SemanticSearchResult]]:
    """Rank extracted sections across the user's papers against a free-text query."""
    clean_query = query.strip()
    if not clean_query:
        return detect_embedding_backend(), []

    stmt = (
        select(ExtractedSection, ResearchPaper)
        .join(ResearchPaper, ExtractedSection.paper_id == ResearchPaper.id)
        .where(
            ResearchPaper.user_id == user_id,
            ExtractedSection.section_name != "references",
        )
    )
    rows = list(db.execute(stmt).all())
    if not rows:
        return detect_embedding_backend(), []

    corpus = [sec.content for sec, _paper in rows]
    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    doc_matrix = vectorizer.fit_transform(corpus)
    query_vec = vectorizer.transform([clean_query])
    scores = cosine_similarity(query_vec, doc_matrix).flatten()

    # Optional keyword boost for exact query phrase presence applied BEFORE ranking
    query_low = clean_query.lower()
    boosted_scores = np.array(
        [
            min(1.0, float(scores[i]) + (0.15 if query_low in rows[i][0].content.lower() else 0.0))
            for i in range(len(rows))
        ],
        dtype=np.float32,
    )
    ranked_indices = np.argsort(boosted_scores)[::-1]

    results: List[SemanticSearchResult] = []
    for idx in ranked_indices:
        final_score = float(boosted_scores[int(idx)])
        if final_score <= 0.01:
            continue
        sec, paper = rows[int(idx)]
        results.append(
            SemanticSearchResult(
                paper_id=paper.id,
                paper_title=_display_title(paper),
                section_id=sec.id,
                section_name=sec.section_name,
                page_number=sec.page_start,
                snippet=_make_snippet(sec.content, clean_query),
                score=round(final_score, 4),
                epistemic_type=EpistemicType.EXTRACTED_FACT,
            )
        )
        if len(results) >= top_k:
            break

    return "tfidf_cosine", results
