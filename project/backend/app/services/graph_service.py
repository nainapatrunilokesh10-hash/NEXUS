"""Knowledge graph construction, topology analytics, and neighborhood queries.

Uses `networkx` when installed, with a pure-Python BFS fallback for connected
components, degree counts, and density so the feature works reliably out of the box.
"""

from collections import deque
import importlib.util
from typing import Dict, List, Sequence, Set, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.enums import EpistemicType
from app.models.intelligence import PaperRelationship
from app.models.paper import ResearchPaper
from app.schemas.graph import (
    GraphEdge,
    GraphNeighborhoodResponse,
    GraphNode,
    GraphStats,
    KnowledgeGraphResponse,
)
from app.services.embedding_service import compute_and_store_embeddings
from app.services.extraction_service import analyze_paper_science

_GRAPH_EPISTEMIC_NOTE = (
    "Paper-to-entity edges represent extracted facts from your uploaded PDFs. "
    "Paper-to-paper similarity/shared-entity edges reflect cross-paper patterns, "
    "and contradiction edges are heuristic AI interpretations requiring human review."
)


def detect_graph_backend() -> str:
    """Return active graph analytics backend identifier."""
    return "networkx" if importlib.util.find_spec("networkx") is not None else "builtin_adjacency"


def _display_title(paper: ResearchPaper) -> str:
    return paper.title or paper.original_filename


def _compute_metrics(
    node_ids: Sequence[str],
    edge_pairs: Sequence[Tuple[str, str]],
) -> Tuple[Dict[str, int], int, float, str]:
    """Compute degree per node, connected component count, and undirected density."""
    n = len(node_ids)
    if n == 0:
        return {}, 0, 0.0, detect_graph_backend()

    if importlib.util.find_spec("networkx") is not None:
        import networkx as nx  # type: ignore[import-not-found]

        g = nx.Graph()
        g.add_nodes_from(node_ids)
        g.add_edges_from(edge_pairs)
        degrees = {nid: int(g.degree(nid)) for nid in node_ids}
        components = int(nx.number_connected_components(g))
        density = round(float(nx.density(g)), 4)
        return degrees, components, density, "networkx"

    # Pure-Python undirected adjacency fallback
    adj: Dict[str, Set[str]] = {nid: set() for nid in node_ids}
    unique_edges: Set[Tuple[str, str]] = set()
    for src, tgt in edge_pairs:
        if src == tgt or src not in adj or tgt not in adj:
            continue
        adj[src].add(tgt)
        adj[tgt].add(src)
        pair = (src, tgt) if src < tgt else (tgt, src)
        unique_edges.add(pair)

    degrees = {nid: len(neighbors) for nid, neighbors in adj.items()}
    visited: Set[str] = set()
    components = 0
    for nid in node_ids:
        if nid in visited:
            continue
        components += 1
        queue = deque([nid])
        visited.add(nid)
        while queue:
            cur = queue.popleft()
            for nxt in adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)

    max_edges = n * (n - 1) / 2
    density = round(len(unique_edges) / max_edges, 4) if max_edges > 0 else 0.0
    return degrees, components, density, "builtin_adjacency"


def get_knowledge_graph(
    db: Session,
    user_id: int,
    include_entities: bool = True,
    relationship_types: Sequence[str] | None = None,
) -> KnowledgeGraphResponse:
    """Build a read-only knowledge graph payload from persisted papers, entities, and edges."""
    papers_stmt = (
        select(ResearchPaper)
        .where(ResearchPaper.user_id == user_id)
        .order_by(ResearchPaper.id.asc())
    )
    papers = list(db.execute(papers_stmt).scalars().all())
    paper_ids = [p.id for p in papers]

    allowed_rel_types = {rt.strip().lower() for rt in relationship_types if rt.strip()} if relationship_types else None

    nodes_map: Dict[str, GraphNode] = {}
    edges: List[GraphEdge] = []
    seen_edge_keys: Set[str] = set()

    def add_edge(edge: GraphEdge) -> None:
        if allowed_rel_types and edge.relationship_type.lower() not in allowed_rel_types:
            return
        if edge.id in seen_edge_keys:
            return
        seen_edge_keys.add(edge.id)
        edges.append(edge)

    for p in papers:
        p_nid = f"paper:{p.id}"
        nodes_map[p_nid] = GraphNode(
            id=p_nid,
            label=_display_title(p),
            node_type="paper",
            entity_id=p.id,
            metadata={
                "filename": p.original_filename,
                "publication_year": p.publication_year,
                "page_count": p.page_count,
                "status": p.status.value,
                "extraction_mode": p.extraction_mode.value if p.extraction_mode else None,
                "algorithms": list(p.dna.algorithms) if p.dna else [],
                "datasets": list(p.dna.datasets) if p.dna else [],
                "evaluation_metrics": list(p.dna.evaluation_metrics) if p.dna else [],
                "research_objective": p.dna.research_objective if p.dna else None,
            },
        )

        if include_entities:
            entity_groups = (
                ("methodology", "uses_method", p.methodologies),
                ("dataset", "uses_dataset", p.datasets),
                ("algorithm", "uses_algorithm", p.algorithms),
                ("topic", "about_topic", p.topics),
            )
            for node_type, rel_type, items in entity_groups:
                for ent in items:
                    e_nid = f"{node_type}:{ent.id}"
                    if e_nid not in nodes_map:
                        nodes_map[e_nid] = GraphNode(
                            id=e_nid,
                            label=ent.name,
                            node_type=node_type,
                            entity_id=ent.id,
                            metadata={"normalized_name": ent.normalized_name},
                        )
                    add_edge(
                        GraphEdge(
                            id=f"{p_nid}->{rel_type}->{e_nid}",
                            source=p_nid,
                            target=e_nid,
                            relationship_type=rel_type,
                            weight=1.0,
                            rationale=f"Paper references {node_type} '{ent.name}'.",
                            epistemic_type=EpistemicType.EXTRACTED_FACT,
                            shared_entities=[ent.name],
                        )
                    )

    if paper_ids:
        rels_stmt = select(PaperRelationship).where(
            PaperRelationship.source_paper_id.in_(paper_ids),
            PaperRelationship.target_paper_id.in_(paper_ids),
        )
        for rel in db.execute(rels_stmt).scalars().all():
            src = f"paper:{rel.source_paper_id}"
            tgt = f"paper:{rel.target_paper_id}"
            if src not in nodes_map or tgt not in nodes_map:
                continue
            add_edge(
                GraphEdge(
                    id=f"rel:{rel.id}",
                    source=src,
                    target=tgt,
                    relationship_type=rel.relationship_type.value,
                    weight=round(float(rel.score), 4),
                    rationale=rel.rationale,
                    epistemic_type=rel.epistemic_type,
                    shared_entities=list(rel.shared_entities),
                )
            )

    node_ids = list(nodes_map.keys())
    edge_pairs = [(e.source, e.target) for e in edges]
    degrees, components, density, backend = _compute_metrics(node_ids, edge_pairs)

    for nid, deg in degrees.items():
        nodes_map[nid].degree = deg

    paper_count = sum(1 for n in nodes_map.values() if n.node_type == "paper")
    entity_count = len(nodes_map) - paper_count

    return KnowledgeGraphResponse(
        nodes=list(nodes_map.values()),
        edges=edges,
        stats=GraphStats(
            total_nodes=len(nodes_map),
            total_edges=len(edges),
            paper_count=paper_count,
            entity_count=entity_count,
            connected_components=components,
            density=density,
            backend=backend,
        ),
        epistemic_note=_GRAPH_EPISTEMIC_NOTE,
    )


def rebuild_knowledge_graph(db: Session, user_id: int) -> KnowledgeGraphResponse:
    """Ensure DNA and paper-to-paper relationships are up-to-date, then return the graph."""
    papers_stmt = (
        select(ResearchPaper)
        .where(ResearchPaper.user_id == user_id)
        .order_by(ResearchPaper.id.asc())
    )
    papers = list(db.execute(papers_stmt).scalars().all())
    for paper in papers:
        if paper.dna is None and paper.sections:
            analyze_paper_science(db, paper)

    compute_and_store_embeddings(db, user_id)
    return get_knowledge_graph(db, user_id, include_entities=True)


def get_graph_node_neighborhood(
    db: Session,
    user_id: int,
    node_id: str,
) -> GraphNeighborhoodResponse:
    """Return one node, its directly connected neighbors, and incident edges."""
    graph = get_knowledge_graph(db, user_id, include_entities=True)
    node_lookup = {n.id: n for n in graph.nodes}
    center = node_lookup.get(node_id)
    if center is None:
        raise NotFoundError("GraphNode", node_id)

    incident_edges = [e for e in graph.edges if e.source == node_id or e.target == node_id]
    neighbor_ids: Set[str] = set()
    for e in incident_edges:
        neighbor_ids.add(e.target if e.source == node_id else e.source)

    neighbors = [node_lookup[nid] for nid in sorted(neighbor_ids) if nid in node_lookup]
    return GraphNeighborhoodResponse(
        center_node=center,
        neighbors=neighbors,
        edges=incident_edges,
    )
