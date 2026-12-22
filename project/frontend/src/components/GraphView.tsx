import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import type { GraphNeighborhoodResponse, GraphNode, KnowledgeGraphResponse } from '../types';
import { EpistemicBadge } from './Badge';

const NODE_COLORS: Record<string, string> = {
  paper: '#38bdf8',
  algorithm: '#a78bfa',
  dataset: '#34d399',
  methodology: '#fbbf24',
  topic: '#f472b6',
};

function computeLayout(nodes: GraphNode[]) {
  const width = 820;
  const height = 500;
  const cx = width / 2;
  const cy = height / 2;

  const papers = nodes.filter((n) => n.node_type === 'paper');
  const entities = nodes.filter((n) => n.node_type !== 'paper');
  const pos: Record<string, { x: number; y: number }> = {};

  const pRadius = papers.length <= 1 ? 0 : Math.min(125, 65 + papers.length * 10);
  papers.forEach((n, i) => {
    const angle = (2 * Math.PI * i) / Math.max(1, papers.length) - Math.PI / 2;
    pos[n.id] = {
      x: cx + Math.cos(angle) * pRadius,
      y: cy + Math.sin(angle) * pRadius,
    };
  });

  const eRadius = Math.min(215, 165 + Math.min(entities.length, 20) * 2);
  entities.forEach((n, i) => {
    const angle = (2 * Math.PI * i) / Math.max(1, entities.length);
    pos[n.id] = {
      x: cx + Math.cos(angle) * eRadius,
      y: cy + Math.sin(angle) * eRadius,
    };
  });

  return { width, height, pos };
}

export function GraphView() {
  const [graph, setGraph] = useState<KnowledgeGraphResponse | null>(null);
  const [includeEntities, setIncludeEntities] = useState(true);
  const [relFilter, setRelFilter] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hood, setHood] = useState<GraphNeighborhoodResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadGraph(withEntities = includeEntities, relationshipTypes = relFilter) {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getGraph(withEntities, relationshipTypes);
      setGraph(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load graph.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadGraph(includeEntities, relFilter);
  }, [includeEntities, relFilter]);

  async function rebuild() {
    setLoading(true);
    setError(null);
    try {
      const data = await api.rebuildGraph();
      setGraph(data);
      setSelectedId(null);
      setHood(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to rebuild graph.');
    } finally {
      setLoading(false);
    }
  }

  async function selectNode(nodeId: string) {
    setSelectedId(nodeId);
    setError(null);
    try {
      const res = await api.getNodeNeighborhood(nodeId);
      setHood(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load neighborhood.');
    }
  }

  const layout = useMemo(() => computeLayout(graph?.nodes ?? []), [graph]);

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Knowledge Graph Explorer</h2>
          <p>Interactive network connecting uploaded papers, algorithms, datasets, methodologies, and topics.</p>
        </div>
        <div className="row">
          <select
            className="select"
            style={{ width: 185 }}
            value={relFilter}
            onChange={(e) => setRelFilter(e.target.value)}
          >
            <option value="">All relationships</option>
            <option value="similar_to">Similar to</option>
            <option value="shares_algorithm">Shares algorithm</option>
            <option value="shares_dataset">Shares dataset</option>
            <option value="shares_method">Shares method</option>
            <option value="shares_topic">Shares topic</option>
            <option value="contradicts">Contradicts</option>
            <option value="uses_algorithm">Uses algorithm</option>
            <option value="uses_dataset">Uses dataset</option>
            <option value="uses_method">Uses method</option>
            <option value="about_topic">About topic</option>
          </select>
          <label className="tag" style={{ cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={includeEntities}
              onChange={(e) => setIncludeEntities(e.target.checked)}
              style={{ marginRight: 6 }}
            />
            Show Concept Nodes
          </label>
          <button className="btn btn-primary" disabled={loading} onClick={rebuild}>
            {loading ? 'Rebuilding...' : 'Rebuild Graph'}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {graph && (
        <>
          <div className="grid-4" style={{ marginBottom: 16 }}>
            <div className="stat-card">
              <div className="stat-label">Nodes</div>
              <div className="stat-value">{graph.stats.total_nodes}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Edges</div>
              <div className="stat-value">{graph.stats.total_edges}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Components</div>
              <div className="stat-value">{graph.stats.connected_components}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Engine</div>
              <div className="stat-value" style={{ fontSize: 16 }}>{graph.stats.backend}</div>
            </div>
          </div>

          <div className="alert alert-info">
            <span className="small">{graph.epistemic_note}</span>
          </div>

          <div className="split-2">
            <div className="card">
              <div className="row" style={{ marginBottom: 10 }}>
                {Object.entries(NODE_COLORS).map(([type, color]) => (
                  <span key={type} className="small muted row" style={{ gap: 5 }}>
                    <span
                      style={{
                        width: 10,
                        height: 10,
                        borderRadius: '50%',
                        background: color,
                        display: 'inline-block',
                      }}
                    />
                    {type}
                  </span>
                ))}
              </div>
              {graph.nodes.length === 0 ? (
                <div className="empty-state">Upload and analyze papers to populate the graph.</div>
              ) : (
                <svg className="graph-canvas" viewBox={`0 0 ${layout.width} ${layout.height}`}>
                  {graph.edges.map((edge) => {
                    const s = layout.pos[edge.source];
                    const t = layout.pos[edge.target];
                    if (!s || !t) return null;
                    const highlighted =
                      selectedId === edge.source || selectedId === edge.target;
                    const stroke =
                      edge.relationship_type === 'contradicts'
                        ? '#fbbf24'
                        : highlighted
                          ? '#38bdf8'
                          : '#334155';
                    return (
                      <line
                        key={edge.id}
                        x1={s.x}
                        y1={s.y}
                        x2={t.x}
                        y2={t.y}
                        stroke={stroke}
                        strokeWidth={highlighted ? 2.2 : 1.1}
                        strokeOpacity={selectedId && !highlighted ? 0.2 : 0.75}
                      />
                    );
                  })}
                  {graph.nodes.map((node) => {
                    const p = layout.pos[node.id];
                    if (!p) return null;
                    const isSelected = selectedId === node.id;
                    const r = node.node_type === 'paper' ? 16 : 9;
                    const color = NODE_COLORS[node.node_type] || '#94a3b8';
                    return (
                      <g
                        key={node.id}
                        transform={`translate(${p.x}, ${p.y})`}
                        style={{ cursor: 'pointer' }}
                        onClick={() => selectNode(node.id)}
                      >
                        <circle
                          r={isSelected ? r + 4 : r}
                          fill={color}
                          fillOpacity={isSelected ? 1 : 0.85}
                          stroke={isSelected ? '#fff' : '#0b1120'}
                          strokeWidth={isSelected ? 2.5 : 1.5}
                        />
                        <text
                          y={r + 13}
                          textAnchor="middle"
                          fontSize="10"
                          fill="#cbd5e1"
                        >
                          {node.label.length > 20 ? `${node.label.slice(0, 19)}…` : node.label}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              )}
            </div>

            <div className="card">
              <h3>Node Inspector</h3>
              {!hood ? (
                <div className="muted small">
                  Click any paper or concept node on the graph to inspect its connections and edge rationales.
                </div>
              ) : (
                <div>
                  <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                    <strong>{hood.center_node.label}</strong>
                    <span className="badge badge-neutral">{hood.center_node.node_type}</span>
                  </div>
                  <div className="muted small" style={{ marginBottom: 10 }}>
                    Node ID: <code>{hood.center_node.id}</code> · Degree: {hood.center_node.degree}
                  </div>
                  <div className="small muted" style={{ marginBottom: 4 }}>
                    Connected Nodes ({hood.neighbors.length})
                  </div>
                  <div style={{ marginBottom: 12 }}>
                    {hood.neighbors.map((nb) => (
                      <button
                        key={nb.id}
                        className="btn btn-sm"
                        style={{ margin: '2px 4px 2px 0' }}
                        onClick={() => selectNode(nb.id)}
                      >
                        {nb.label}
                      </button>
                    ))}
                  </div>
                  <div className="small muted" style={{ marginBottom: 4 }}>
                    Incident Relationships ({hood.edges.length})
                  </div>
                  {hood.edges.slice(0, 12).map((e) => (
                    <div key={e.id} className="passage-box" style={{ marginBottom: 6 }}>
                      <div className="row" style={{ justifyContent: 'space-between' }}>
                        <strong>{e.relationship_type.replace(/_/g, ' ')}</strong>
                        <EpistemicBadge type={e.epistemic_type} />
                      </div>
                      <div className="muted small" style={{ marginTop: 3 }}>{e.rationale}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
