import { useEffect, useState } from 'react';
import { api } from '../api';
import type { DNACompareResponse, PaperAnalysisResponse, PaperSummary } from '../types';
import { EpistemicBadge } from './Badge';

interface Props {
  papers: PaperSummary[];
  initialPaperId: number | null;
}

export function DnaView({ papers, initialPaperId }: Props) {
  const [selectedId, setSelectedId] = useState<number | null>(
    initialPaperId ?? papers[0]?.id ?? null,
  );
  const [analysis, setAnalysis] = useState<PaperAnalysisResponse | null>(null);
  const [compareIds, setCompareIds] = useState<number[]>([]);
  const [comparison, setComparison] = useState<DNACompareResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialPaperId) setSelectedId(initialPaperId);
    else if (!selectedId && papers[0]) setSelectedId(papers[0].id);
  }, [initialPaperId, papers]);

  useEffect(() => {
    if (!selectedId) {
      setAnalysis(null);
      return;
    }
    setLoading(true);
    setError(null);
    api
      .getPaperAnalysis(selectedId)
      .then(setAnalysis)
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load DNA.'))
      .finally(() => setLoading(false));
  }, [selectedId]);

  async function reanalyze() {
    if (!selectedId) return;
    setLoading(true);
    setError(null);
    try {
      const updated = await api.analyzePaper(selectedId);
      setAnalysis(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Re-analysis failed.');
    } finally {
      setLoading(false);
    }
  }

  function toggleCompare(id: number) {
    setCompareIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  }

  async function runCompare() {
    if (compareIds.length < 2) return;
    setError(null);
    try {
      const res = await api.compareDna(compareIds);
      setComparison(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'DNA comparison failed.');
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Research DNA & Comparator</h2>
          <p>Inspect structured scientific fingerprints and compare fields side-by-side across papers.</p>
        </div>
        <div className="row">
          <select
            className="select"
            style={{ width: 280 }}
            value={selectedId ?? ''}
            onChange={(e) => setSelectedId(Number(e.target.value) || null)}
          >
            <option value="">Select a paper...</option>
            {papers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title || p.original_filename}
              </option>
            ))}
          </select>
          <button className="btn btn-primary" disabled={!selectedId || loading} onClick={reanalyze}>
            Re-Analyze Paper
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {loading && <div className="alert alert-info">Loading Research DNA...</div>}

      {analysis && (
        <>
          <div className="card">
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
              <div>
                <h3 style={{ margin: 0 }}>{analysis.paper.title || analysis.paper.original_filename}</h3>
                <div className="muted small">
                  Mode: <strong>{analysis.dna.extraction_mode}</strong> · {analysis.dna.evidence_count} linked evidence passage(s)
                </div>
              </div>
              <EpistemicBadge type="extracted_fact" />
            </div>

            <div className="grid-2">
              <div>
                <div className="small muted">Research Problem</div>
                <p style={{ marginTop: 4 }}>{analysis.dna.research_problem || 'Not stated / not extracted.'}</p>

                <div className="small muted">Research Objective</div>
                <p style={{ marginTop: 4 }}>{analysis.dna.research_objective || 'Not stated / not extracted.'}</p>

                <div className="small muted">Methodology</div>
                <p style={{ marginTop: 4 }}>{analysis.dna.methodology || 'Not stated / not extracted.'}</p>

                <div className="small muted">Experimental Setup</div>
                <p style={{ marginTop: 4 }}>{analysis.dna.experimental_setup || 'Not stated / not extracted.'}</p>

                <div className="small muted">Results Summary</div>
                <p style={{ marginTop: 4 }}>{analysis.dna.results_summary || 'Not stated / not extracted.'}</p>
              </div>
              <div>
                <div className="small muted" style={{ marginBottom: 4 }}>Algorithms</div>
                <div style={{ marginBottom: 10 }}>
                  {analysis.dna.algorithms.length
                    ? analysis.dna.algorithms.map((a) => <span key={a} className="tag">{a}</span>)
                    : <span className="muted small">None extracted</span>}
                </div>

                <div className="small muted" style={{ marginBottom: 4 }}>Datasets</div>
                <div style={{ marginBottom: 10 }}>
                  {analysis.dna.datasets.length
                    ? analysis.dna.datasets.map((d) => <span key={d} className="tag">{d}</span>)
                    : <span className="muted small">None extracted</span>}
                </div>

                <div className="small muted" style={{ marginBottom: 4 }}>Evaluation Metrics</div>
                <div style={{ marginBottom: 10 }}>
                  {analysis.dna.evaluation_metrics.length
                    ? analysis.dna.evaluation_metrics.map((m) => <span key={m} className="tag">{m}</span>)
                    : <span className="muted small">None extracted</span>}
                </div>

                <div className="small muted" style={{ marginBottom: 4 }}>Topics</div>
                <div>
                  {analysis.dna.topics.length
                    ? analysis.dna.topics.map((t) => <span key={t.id} className="tag">{t.name}</span>)
                    : <span className="muted small">None extracted</span>}
                </div>
              </div>
            </div>

            <div className="grid-3" style={{ marginTop: 12 }}>
              <div>
                <h4 className="small muted" style={{ marginBottom: 6 }}>Key Findings</h4>
                {analysis.dna.key_findings.length ? (
                  <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                    {analysis.dna.key_findings.map((f, i) => <li key={i}>{f}</li>)}
                  </ul>
                ) : <span className="muted small">None extracted</span>}
              </div>
              <div>
                <h4 className="small muted" style={{ marginBottom: 6 }}>Limitations</h4>
                {analysis.dna.limitations.length ? (
                  <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                    {analysis.dna.limitations.map((f, i) => <li key={i}>{f}</li>)}
                  </ul>
                ) : <span className="muted small">None extracted</span>}
              </div>
              <div>
                <h4 className="small muted" style={{ marginBottom: 6 }}>Future Directions</h4>
                {analysis.dna.future_directions.length ? (
                  <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                    {analysis.dna.future_directions.map((f, i) => <li key={i}>{f}</li>)}
                  </ul>
                ) : <span className="muted small">None extracted</span>}
              </div>
            </div>
          </div>

          <div className="card">
            <h3>Traceable Evidence ({analysis.evidence.length})</h3>
            {analysis.evidence.slice(0, 12).map((ev) => (
              <div key={ev.id} className="passage-box">
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <strong>{ev.field_name.replace(/_/g, ' ')}: {ev.claim}</strong>
                  <span className="badge badge-neutral">p.{ev.page_number ?? '?'}</span>
                </div>
                <div className="muted small" style={{ marginTop: 4 }}>{ev.passage}</div>
              </div>
            ))}
          </div>
        </>
      )}

      <div className="card">
        <h3>Side-by-Side DNA Comparison</h3>
        <p className="muted small" style={{ marginTop: 0 }}>
          Select 2 or more papers to compute shared and unique scientific attributes.
        </p>
        <div className="row" style={{ marginBottom: 12 }}>
          {papers.map((p) => (
            <label key={p.id} className="tag" style={{ cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={compareIds.includes(p.id)}
                onChange={() => toggleCompare(p.id)}
                style={{ marginRight: 6 }}
              />
              {p.title || p.original_filename}
            </label>
          ))}
        </div>
        <button className="btn btn-primary" disabled={compareIds.length < 2} onClick={runCompare}>
          Compare Selected ({compareIds.length})
        </button>

        {comparison && (
          <div style={{ marginTop: 16 }}>
            <div className="alert alert-info">
              <EpistemicBadge type={comparison.epistemic_type} />{' '}
              <span className="small">{comparison.note}</span>
            </div>
            <div className="grid-3" style={{ marginBottom: 12 }}>
              <div className="stat-card">
                <div className="stat-label">Shared Algorithms</div>
                <div className="small">{comparison.shared_algorithms.join(', ') || 'None'}</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Shared Datasets</div>
                <div className="small">{comparison.shared_datasets.join(', ') || 'None'}</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Shared Metrics</div>
                <div className="small">{comparison.shared_metrics.join(', ') || 'None'}</div>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Dimension</th>
                    <th>Coverage</th>
                    <th>Common (All)</th>
                    {comparison.papers.map((p) => (
                      <th key={p.id}>
                        {p.title || p.original_filename}
                        {comparison.completeness_by_paper?.[String(p.id)] !== undefined && (
                          <div className="muted small" style={{ fontWeight: 400 }}>
                            {comparison.completeness_by_paper[String(p.id)]}% complete
                          </div>
                        )}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {comparison.field_diffs.map((d) => {
                    const partialEntries = Object.entries(d.partial_overlaps || {});
                    return (
                      <tr key={d.field_name}>
                        <td>
                          <strong>{d.field_name.replace(/_/g, ' ')}</strong>
                          {d.meaning && (
                            <div className="muted small" style={{ marginTop: 3 }}>{d.meaning}</div>
                          )}
                        </td>
                        <td className="small">
                          {d.coverage_count}/{comparison.papers.length}
                        </td>
                        <td className="small">
                          <div>{d.common_items.join(', ') || '—'}</div>
                          {partialEntries.length > 0 && (
                            <div className="muted" style={{ marginTop: 4 }}>
                              Partial: {partialEntries.slice(0, 4).map(([k, ids]) => `${k} (${ids.length})`).join(', ')}
                            </div>
                          )}
                        </td>
                        {comparison.papers.map((p) => {
                          const val = d.values_by_paper[String(p.id)];
                          return (
                            <td key={p.id} className="small">
                              {Array.isArray(val) ? val.join(', ') || '—' : val || '—'}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
