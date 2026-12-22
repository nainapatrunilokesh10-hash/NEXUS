import { FormEvent, useEffect, useState } from 'react';
import { api } from '../api';
import type {
  CrossPaperComparisonResponse,
  EntityFrequencyItem,
  PaperSummary,
  SemanticSearchResponse,
} from '../types';
import { EpistemicBadge } from './Badge';

function FreqBars({ title, items }: { title: string; items: EntityFrequencyItem[] }) {
  return (
    <div className="card">
      <h3>{title}</h3>
      {items.length === 0 ? (
        <div className="muted small">No entities extracted yet.</div>
      ) : (
        items.slice(0, 8).map((item) => (
          <div className="bar-row" key={item.name}>
            <div title={item.name} style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {item.name}
            </div>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${Math.min(100, item.percentage)}%` }} />
            </div>
            <div className="muted small" style={{ textAlign: 'right' }}>
              {item.count} ({item.percentage}%)
            </div>
          </div>
        ))
      )}
    </div>
  );
}

export function ComparisonView({ papers }: { papers: PaperSummary[] }) {
  const [data, setData] = useState<CrossPaperComparisonResponse | null>(null);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [query, setQuery] = useState('');
  const [searchRes, setSearchRes] = useState<SemanticSearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function togglePaper(id: number) {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  }

  async function loadComparison(ids: number[] = selectedIds) {
    setLoading(true);
    setError(null);
    try {
      const res = await api.compareCorpus(ids.length > 0 ? ids : undefined);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to build comparison.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadComparison([]);
  }, []);

  async function handleSearch(e: FormEvent) {
    e.preventDefault();
    if (query.trim().length < 2) return;
    setError(null);
    try {
      const res = await api.search(query.trim(), 10);
      setSearchRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Search failed.');
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Cross-Paper Comparison Studio</h2>
          <p>Corpus matrix, entity frequencies, topic clusters, similarity heatmap, conflicts, and semantic search.</p>
        </div>
        <button className="btn btn-primary" disabled={loading} onClick={() => loadComparison(selectedIds)}>
          {loading ? 'Refreshing...' : selectedIds.length > 0 ? `Compare Selected (${selectedIds.length})` : 'Recompute Comparison'}
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {papers.length > 0 && (
        <div className="card" style={{ marginBottom: 16 }}>
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
            <h3 style={{ margin: 0 }}>Filter Papers (optional)</h3>
            {selectedIds.length > 0 && (
              <button
                className="btn btn-sm"
                onClick={() => {
                  setSelectedIds([]);
                  loadComparison([]);
                }}
              >
                Clear Filter
              </button>
            )}
          </div>
          <div className="row">
            {papers.map((p) => (
              <label key={p.id} className="tag" style={{ cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={selectedIds.includes(p.id)}
                  onChange={() => togglePaper(p.id)}
                  style={{ marginRight: 6 }}
                />
                {p.title || p.original_filename}
              </label>
            ))}
          </div>
        </div>
      )}

      <div className="card">
        <h3>Semantic Section Search</h3>
        <form onSubmit={handleSearch} className="row">
          <input
            className="input"
            style={{ flex: 1, minWidth: 240 }}
            placeholder="Search across all extracted paper sections..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button className="btn btn-primary" type="submit">Search</button>
        </form>
        {searchRes && (
          <div style={{ marginTop: 12 }}>
            <div className="muted small" style={{ marginBottom: 8 }}>
              {searchRes.total_hits} hit(s) via {searchRes.backend}
            </div>
            {searchRes.results.map((hit) => (
              <div key={`${hit.section_id}-${hit.paper_id}`} className="passage-box">
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <strong>{hit.paper_title} — {hit.section_name}</strong>
                  <span className="badge badge-pattern">
                    p.{hit.page_number ?? '?'} · score {hit.score.toFixed(2)}
                  </span>
                </div>
                <div className="muted small" style={{ marginTop: 4 }}>{hit.snippet}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      {data && (
        <>
          <div className="alert alert-info" style={{ marginTop: 16 }}>
            <EpistemicBadge type="cross_paper_pattern" />{' '}
            <span className="small">{data.epistemic_note}</span>
          </div>

          <div className="grid-2" style={{ marginBottom: 16 }}>
            <FreqBars title="Dataset Frequency" items={data.dataset_frequency} />
            <FreqBars title="Algorithm Frequency" items={data.algorithm_frequency} />
          </div>
          <div className="grid-2" style={{ marginBottom: 16 }}>
            <FreqBars title="Methodology Frequency" items={data.methodology_frequency} />
            <FreqBars title="Topic Frequency" items={data.topic_frequency} />
          </div>

          <div className="card">
            <h3>Comparison Matrix ({data.papers_analyzed} paper(s))</h3>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Paper</th>
                    <th>Algorithms</th>
                    <th>Datasets</th>
                    <th>Metrics</th>
                    <th>Topics</th>
                  </tr>
                </thead>
                <tbody>
                  {data.matrix_rows.map((row) => (
                    <tr key={row.paper_id}>
                      <td>
                        <strong>{row.title}</strong>
                        <div className="muted small">{row.publication_year || '—'}</div>
                      </td>
                      <td className="small">{row.algorithms.join(', ') || '—'}</td>
                      <td className="small">{row.datasets.join(', ') || '—'}</td>
                      <td className="small">{row.evaluation_metrics.join(', ') || '—'}</td>
                      <td className="small">{row.topics.join(', ') || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid-2" style={{ marginTop: 16 }}>
            <div className="card">
              <h3>Similarity Matrix ({data.similarity_matrix.embedding_backend})</h3>
              {data.similarity_matrix.matrix.length === 0 ? (
                <div className="muted small">Upload papers to compute pairwise similarity.</div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th />
                        {data.similarity_matrix.paper_titles.map((t, idx) => (
                          <th key={idx} title={t}>P{idx + 1}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {data.similarity_matrix.matrix.map((row, i) => (
                        <tr key={i}>
                          <th title={data.similarity_matrix.paper_titles[i]}>P{i + 1}</th>
                          {row.map((val, j) => (
                            <td
                              key={j}
                              className="small"
                              style={{
                                background: `rgba(56, 189, 248, ${Math.max(0.05, val * 0.55)})`,
                                textAlign: 'center',
                              }}
                            >
                              {val.toFixed(2)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="card">
              <h3>Topic Clusters</h3>
              {data.similarity_matrix.clusters.length === 0 ? (
                <div className="muted small">No clusters yet.</div>
              ) : (
                data.similarity_matrix.clusters.map((c) => (
                  <div key={c.cluster_id} className="passage-box" style={{ marginBottom: 8 }}>
                    <strong>Cluster {c.cluster_id + 1}: {c.label}</strong>
                    <div className="muted small" style={{ marginTop: 4 }}>
                      {c.paper_titles.join(' · ')}
                    </div>
                  </div>
                ))
              )}

              {data.similarity_matrix.top_pairs.length > 0 && (
                <>
                  <h4 className="small muted" style={{ margin: '14px 0 6px' }}>Top Related Pairs</h4>
                  {data.similarity_matrix.top_pairs.slice(0, 5).map((pair, idx) => (
                    <div key={idx} className="row small" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
                      <span>{pair.source_title} ↔ {pair.target_title}</span>
                      <span className="badge badge-pattern">{pair.similarity_score.toFixed(2)}</span>
                    </div>
                  ))}
                </>
              )}
            </div>
          </div>

          <div className="grid-2" style={{ marginTop: 16 }}>
            <div className="card">
              <h3>Repeated Limitations</h3>
              {data.repeated_limitations.length === 0 ? (
                <div className="muted small">No repeated limitation themes detected yet.</div>
              ) : (
                data.repeated_limitations.map((lim) => (
                  <div key={lim.theme} className="passage-box" style={{ marginBottom: 8 }}>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong>{lim.theme}</strong>
                      <span className="badge badge-pattern">{lim.count} papers</span>
                    </div>
                    <div className="muted small" style={{ marginTop: 4 }}>
                      {lim.sample_statements[0]}
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="card">
              <h3>Conflict Candidates (Human Review)</h3>
              {data.conflict_candidates.length === 0 ? (
                <div className="muted small">No opposing-polarity findings detected across shared contexts.</div>
              ) : (
                data.conflict_candidates.map((c, idx) => (
                  <div key={idx} className="passage-box" style={{ borderLeftColor: 'var(--warning)', marginBottom: 8 }}>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong>Context: {c.shared_context}</strong>
                      <EpistemicBadge type={c.epistemic_type} />
                    </div>
                    <div className="small" style={{ marginTop: 4 }}>
                      <strong>{c.paper_a_title}:</strong> {c.paper_a_claim}
                    </div>
                    <div className="small" style={{ marginTop: 4 }}>
                      <strong>{c.paper_b_title}:</strong> {c.paper_b_claim}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
