import { FormEvent, useEffect, useState } from 'react';
import { api } from '../api';
import type {
  AutoCompareResponse,
  CrossPaperComparisonResponse,
  EntityFrequencyItem,
  IntegrationStatusResponse,
  LatestPapersCompareResponse,
  PaperSummary,
  SemanticSearchResponse,
} from '../types';
import { EpistemicBadge } from './Badge';

type MatrixRow = CrossPaperComparisonResponse['matrix_rows'][number];

function _getMatrixAspectText(row: MatrixRow, field: string): string {
  switch (field) {
    case 'research_problem':
      return (row.research_problem || '').trim();
    case 'research_objective':
      return (row.research_objective || '').trim();
    case 'methodology':
      return (row.methodology || row.methodologies.join(', ') || '').trim();
    case 'algorithms':
      return row.algorithms.join(', ').trim();
    case 'datasets':
      return row.datasets.join(', ').trim();
    case 'experimental_setup':
      return (row.experimental_setup || '').trim();
    case 'evaluation_metrics':
      return row.evaluation_metrics.join(', ').trim();
    case 'results_summary':
      return (row.results_summary || '').trim();
    case 'key_findings':
      return row.key_findings.join(' · ').trim();
    case 'limitations':
      return row.limitations.join(' · ').trim();
    case 'future_directions':
      return (row.future_directions || []).join(' · ').trim();
    case 'topics':
      return row.topics.join(', ').trim();
    default:
      return '';
  }
}

function renderMatrixCell(row: MatrixRow, field: string, allRows: MatrixRow[]) {
  const value = _getMatrixAspectText(row, field);
  if (value) {
    return <span className="small">{value}</span>;
  }
  const otherRowsWithData = allRows.filter(
    (other) => other.paper_id !== row.paper_id && _getMatrixAspectText(other, field).length > 0,
  ).length;
  return (
    <span className="muted small" style={{ fontStyle: 'italic' }}>
      {otherRowsWithData > 0
        ? `No data in this paper (${otherRowsWithData} other paper${otherRowsWithData === 1 ? '' : 's'} have data on this field).`
        : 'No data in this paper (no other papers have data on this field either).'}
    </span>
  );
}

function FreqBars({ title, meaning, items }: { title: string; meaning: string; items: EntityFrequencyItem[] }) {
  return (
    <div className="card">
      <h3>{title}</h3>
      <div className="muted small" style={{ marginTop: -6, marginBottom: 10 }}>{meaning}</div>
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
              {item.count} ({item.percentage.toFixed(1)}%)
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
  const [showAllAspects, setShowAllAspects] = useState(true);
  const [query, setQuery] = useState('');
  const [searchRes, setSearchRes] = useState<SemanticSearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Auto-Compare & Latest Papers (<= 2 months) state
  const [integrations, setIntegrations] = useState<IntegrationStatusResponse | null>(null);
  const [targetPaperId, setTargetPaperId] = useState<number | null>(papers[0]?.id ?? null);
  const [recentDays, setRecentDays] = useState<number>(60);
  const [customLatestQuery, setCustomLatestQuery] = useState('');
  const [autoBusy, setAutoBusy] = useState(false);
  const [latestBusy, setLatestBusy] = useState(false);
  const [autoResult, setAutoResult] = useState<AutoCompareResponse | null>(null);
  const [latestResult, setLatestResult] = useState<LatestPapersCompareResponse | null>(null);

  useEffect(() => {
    if (!targetPaperId && papers.length > 0) {
      setTargetPaperId(papers[0].id);
    }
  }, [papers, targetPaperId]);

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
    api.getIntegrations().then(setIntegrations).catch(() => setIntegrations(null));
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

  async function handleAutoCompare() {
    if (!targetPaperId) return;
    setAutoBusy(true);
    setError(null);
    try {
      const res = await api.autoComparePaper(targetPaperId);
      setAutoResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Auto-comparison failed.');
    } finally {
      setAutoBusy(false);
    }
  }

  async function handleCompareLatest() {
    if (!targetPaperId) return;
    setLatestBusy(true);
    setError(null);
    try {
      const res = await api.compareWithLatest(
        targetPaperId,
        Math.min(60, Math.max(1, recentDays)),
        5,
        customLatestQuery || undefined,
      );
      setLatestResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Latest-paper comparison failed.');
    } finally {
      setLatestBusy(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Cross-Paper Comparison Studio</h2>
          <p>
            Comprehensive 12-aspect comparison, automatic corpus benchmarking, latest-paper discovery (≤ 2 months),
            similarity heatmap, conflicts, and semantic search.
          </p>
        </div>
        <button className="btn btn-primary" disabled={loading} onClick={() => loadComparison(selectedIds)}>
          {loading ? 'Refreshing...' : selectedIds.length > 0 ? `Compare Selected (${selectedIds.length})` : 'Recompute Comparison'}
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {/* Auto-Compare & Latest Papers (<= 2 months) Studio */}
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
          <div>
            <h3 style={{ margin: 0 }}>Auto-Compare &amp; Latest Papers (Max 2 Months)</h3>
            <div className="muted small" style={{ marginTop: 2 }}>
              Automatically compare an uploaded PDF against existing library papers or recent literature published within 60 days.
            </div>
          </div>
          {integrations && (
            <div className="row">
              <span className={`badge ${integrations.gemini_configured ? 'badge-pattern' : 'badge-neutral'}`}>
                Gemini: {integrations.gemini_configured ? 'Connected' : 'Local Fallback'}
              </span>
              <span className={`badge ${integrations.scispace_configured ? 'badge-pattern' : 'badge-neutral'}`}>
                SciSpace: {integrations.scispace_configured ? 'Connected' : 'Fallback APIs'}
              </span>
            </div>
          )}
        </div>

        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <select
            className="select"
            style={{ minWidth: 240, flex: '1 1 240px' }}
            value={targetPaperId ?? ''}
            onChange={(e) => setTargetPaperId(Number(e.target.value) || null)}
          >
            <option value="">Select uploaded PDF...</option>
            {papers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title || p.original_filename}
              </option>
            ))}
          </select>

          <select
            className="select"
            style={{ width: 170 }}
            value={recentDays}
            onChange={(e) => setRecentDays(Math.min(60, Number(e.target.value) || 60))}
            title="Maximum allowed window is 60 days (2 months)"
          >
            <option value={14}>Last 14 days</option>
            <option value={30}>Last 30 days (1 mo)</option>
            <option value={60}>Last 60 days (2 mo max)</option>
          </select>

          <input
            className="input"
            style={{ minWidth: 200, flex: '1 1 200px' }}
            placeholder="Optional custom query for latest papers..."
            value={customLatestQuery}
            onChange={(e) => setCustomLatestQuery(e.target.value)}
          />

          <button
            className="btn btn-primary"
            disabled={!targetPaperId || autoBusy}
            onClick={handleAutoCompare}
          >
            {autoBusy ? 'Comparing...' : 'Compare with Existing'}
          </button>

          <button
            className="btn"
            disabled={!targetPaperId || latestBusy}
            onClick={handleCompareLatest}
          >
            {latestBusy ? 'Searching...' : 'Compare Latest (≤ 2 mo)'}
          </button>
        </div>

        {autoResult && (
          <div style={{ marginTop: 16 }}>
            <div className="alert alert-info">
              <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
                <strong>Existing-Corpus Auto-Comparison: {autoResult.target_paper_title}</strong>
                <span className="badge badge-pattern">
                  {autoResult.synthesis_mode} · {autoResult.existing_papers_count} existing paper(s)
                  {autoResult.overall_overlap_pct !== null && autoResult.overall_overlap_pct !== undefined
                    ? ` · ${autoResult.overall_overlap_pct.toFixed(1)}% overlap`
                    : ''}
                </span>
              </div>
              <div className="small">{autoResult.overall_summary}</div>
              {autoResult.overall_overlap_formula && (
                <div className="small" style={{ marginTop: 4 }}>
                  <strong>Percentage basis:</strong> {autoResult.overall_overlap_formula}
                </div>
              )}
              <div className="muted small" style={{ marginTop: 4 }}>{autoResult.notes}</div>
            </div>

            {autoResult.aspect_comparisons.length === 0 ? (
              <div className="empty-state">
                No valid non-null comparisons available yet between this PDF and your existing library.
              </div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Research Aspect &amp; Meaning</th>
                      <th>Uploaded PDF</th>
                      <th>Existing Papers</th>
                      <th>Overlap &amp; Exact %</th>
                      <th>Delta / Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {autoResult.aspect_comparisons.map((row) => (
                      <tr key={row.aspect}>
                        <td>
                          <strong>{row.label}</strong>
                          {row.meaning && <div className="muted small" style={{ marginTop: 3 }}>{row.meaning}</div>}
                        </td>
                        <td className="small">{row.target_value}</td>
                        <td className="small">{row.compared_summary}</td>
                        <td className="small">
                          <div>{row.overlap_notes}</div>
                          {row.overlap_pct !== null && row.overlap_pct !== undefined && (
                            <div className="badge badge-pattern" style={{ marginTop: 4 }}>
                              {row.overlap_pct.toFixed(1)}%
                            </div>
                          )}
                          {row.overlap_formula && (
                            <div className="muted" style={{ marginTop: 3 }}>{row.overlap_formula}</div>
                          )}
                        </td>
                        <td className="small">
                          <div>{row.gap_or_delta}</div>
                          {row.reason && (
                            <div className="muted" style={{ marginTop: 3 }}>
                              <strong>Why valid:</strong> {row.reason}
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {latestResult && (
          <div style={{ marginTop: 16 }}>
            <div className="alert alert-info">
              <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
                <strong>Latest Papers Comparison (≤ {latestResult.max_days} days)</strong>
                <span className="badge badge-pattern">
                  source: {latestResult.discovery_source} · {latestResult.synthesis_mode} · {latestResult.latest_papers_found} found
                </span>
              </div>
              <div className="small">{latestResult.overall_summary}</div>
              <div className="small" style={{ marginTop: 4 }}>
                <strong>Novelty Assessment:</strong> {latestResult.novelty_assessment}
              </div>
              <div className="muted small" style={{ marginTop: 4 }}>
                Date Window: {latestResult.window_start} → {latestResult.window_end} · Query: &ldquo;{latestResult.search_query}&rdquo;
              </div>
            </div>

            {latestResult.latest_papers.length > 0 && (
              <div className="grid-2" style={{ marginBottom: 12 }}>
                {latestResult.latest_papers.map((lp) => (
                  <div key={lp.paper_id} className="passage-box">
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong>
                        {lp.url ? (
                          <a href={lp.url} target="_blank" rel="noreferrer">{lp.title}</a>
                        ) : (
                          lp.title
                        )}
                      </strong>
                      <span className="badge badge-neutral">
                        {lp.published_date} ({lp.days_old}d ago) · {lp.source}
                      </span>
                    </div>
                    {lp.authors.length > 0 && (
                      <div className="muted small" style={{ marginTop: 3 }}>{lp.authors.join(', ')}</div>
                    )}
                    {lp.abstract && (
                      <div className="small muted" style={{ marginTop: 4 }}>
                        {lp.abstract.length > 220 ? `${lp.abstract.slice(0, 220)}...` : lp.abstract}
                      </div>
                    )}
                    {(lp.algorithms.length > 0 || lp.datasets.length > 0 || lp.evaluation_metrics.length > 0) && (
                      <div className="row" style={{ marginTop: 6, flexWrap: 'wrap' }}>
                        {lp.algorithms.slice(0, 3).map((a) => <span key={`a-${a}`} className="tag">{a}</span>)}
                        {lp.datasets.slice(0, 3).map((d) => <span key={`d-${d}`} className="tag">{d}</span>)}
                        {lp.evaluation_metrics.slice(0, 3).map((m) => <span key={`m-${m}`} className="tag">{m}</span>)}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {latestResult.aspect_comparisons.length === 0 ? (
              <div className="empty-state">
                No valid non-null aspect comparisons available for the retrieved papers.
              </div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Research Aspect &amp; Meaning</th>
                      <th>Uploaded PDF</th>
                      <th>Latest Papers (≤ 2 mo)</th>
                      <th>Overlap &amp; Exact %</th>
                      <th>Delta / Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {latestResult.aspect_comparisons.map((row) => (
                      <tr key={row.aspect}>
                        <td>
                          <strong>{row.label}</strong>
                          {row.meaning && <div className="muted small" style={{ marginTop: 3 }}>{row.meaning}</div>}
                        </td>
                        <td className="small">{row.target_value}</td>
                        <td className="small">{row.compared_summary}</td>
                        <td className="small">
                          <div>{row.overlap_notes}</div>
                          {row.overlap_pct !== null && row.overlap_pct !== undefined && (
                            <div className="badge badge-pattern" style={{ marginTop: 4 }}>
                              {row.overlap_pct.toFixed(1)}%
                            </div>
                          )}
                          {row.overlap_formula && (
                            <div className="muted" style={{ marginTop: 3 }}>{row.overlap_formula}</div>
                          )}
                        </td>
                        <td className="small">
                          <div>{row.gap_or_delta}</div>
                          {row.reason && (
                            <div className="muted" style={{ marginTop: 3 }}>
                              <strong>Why valid:</strong> {row.reason}
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {(latestResult.advancements_in_latest.length > 0 || latestResult.recommended_followups.length > 0) && (
              <div className="grid-2" style={{ marginTop: 12 }}>
                <div className="passage-box">
                  <strong>Advancements in Latest 2 Months</strong>
                  <ul className="small" style={{ margin: '6px 0 0 18px', padding: 0 }}>
                    {latestResult.advancements_in_latest.map((a, i) => <li key={i}>{a}</li>)}
                  </ul>
                </div>
                <div className="passage-box">
                  <strong>Recommended Follow-Ups</strong>
                  <ul className="small" style={{ margin: '6px 0 0 18px', padding: 0 }}>
                    {latestResult.recommended_followups.map((f, i) => <li key={i}>{f}</li>)}
                  </ul>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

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
            <FreqBars
              title="Dataset Frequency"
              meaning="Share of analyzed papers using each dataset (count ÷ total papers × 100)."
              items={data.dataset_frequency}
            />
            <FreqBars
              title="Algorithm Frequency"
              meaning="Share of analyzed papers using each model or algorithm (count ÷ total papers × 100)."
              items={data.algorithm_frequency}
            />
          </div>
          <div className="grid-3" style={{ marginBottom: 16 }}>
            <FreqBars
              title="Methodology Frequency"
              meaning="Share of analyzed papers using each research methodology (count ÷ total papers × 100)."
              items={data.methodology_frequency}
            />
            <FreqBars
              title="Evaluation Metric Frequency"
              meaning="Share of analyzed papers reporting each metric (count ÷ total papers × 100)."
              items={data.metric_frequency}
            />
            <FreqBars
              title="Topic Frequency"
              meaning="Share of analyzed papers tagged with each research topic (count ÷ total papers × 100)."
              items={data.topic_frequency}
            />
          </div>

          {data.aspect_coverage && data.aspect_coverage.length > 0 && (
            <div className="card" style={{ marginBottom: 16 }}>
              <h3>12-Aspect Extraction Coverage Audit</h3>
              <div className="muted small" style={{ marginTop: -6, marginBottom: 12 }}>
                What this means: exact percentage of your analyzed papers where each canonical research aspect was successfully extracted (covered papers ÷ total papers × 100).
              </div>
              <div className="grid-3">
                {data.aspect_coverage.map((item) => (
                  <div key={item.aspect} className="stat-card">
                    <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
                      <span className="small" style={{ fontWeight: 600 }}>{item.label}</span>
                      <span className="muted small">{item.covered_count}/{item.total_papers}</span>
                    </div>
                    <div className="bar-track">
                      <div className="bar-fill" style={{ width: `${Math.min(100, item.coverage_pct)}%` }} />
                    </div>
                    <div className="muted small" style={{ marginTop: 4 }}>
                      {item.coverage_pct.toFixed(1)}% covered
                    </div>
                    {item.meaning && (
                      <div className="muted small" style={{ marginTop: 4, fontSize: '0.78rem' }}>
                        {item.meaning}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="card">
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
              <h3 style={{ margin: 0 }}>Comparison Matrix ({data.papers_analyzed} paper(s))</h3>
              <button
                className="btn btn-sm"
                onClick={() => setShowAllAspects((prev) => !prev)}
              >
                {showAllAspects ? 'Compact View' : 'Show All 12 Aspects'}
              </button>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Paper</th>
                    <th>Completeness</th>
                    {showAllAspects && <th>Problem</th>}
                    {showAllAspects && <th>Objective</th>}
                    {showAllAspects && <th>Methodology</th>}
                    <th>Algorithms</th>
                    <th>Datasets</th>
                    {showAllAspects && <th>Experimental Setup</th>}
                    <th>Metrics</th>
                    {showAllAspects && <th>Results Summary</th>}
                    {showAllAspects && <th>Key Findings</th>}
                    {showAllAspects && <th>Limitations</th>}
                    {showAllAspects && <th>Future Directions</th>}
                    <th>Topics</th>
                  </tr>
                </thead>
                <tbody>
                  {data.matrix_rows.map((row) => (
                    <tr key={row.paper_id}>
                      <td>
                        <strong>{row.title}</strong>
                        <div className="muted small">
                          {row.publication_year ? `Year: ${row.publication_year}` : 'Publication year not extracted'}
                        </div>
                      </td>
                      <td className="small">
                        <strong>
                          {row.completeness_score !== undefined
                            ? `${row.completeness_score.toFixed(1)}%`
                            : '0.0%'}
                        </strong>
                        <div className="muted" style={{ fontSize: '0.75rem' }}>of 12 aspects</div>
                      </td>
                      {showAllAspects && <td>{renderMatrixCell(row, 'research_problem', data.matrix_rows)}</td>}
                      {showAllAspects && <td>{renderMatrixCell(row, 'research_objective', data.matrix_rows)}</td>}
                      {showAllAspects && <td>{renderMatrixCell(row, 'methodology', data.matrix_rows)}</td>}
                      <td>{renderMatrixCell(row, 'algorithms', data.matrix_rows)}</td>
                      <td>{renderMatrixCell(row, 'datasets', data.matrix_rows)}</td>
                      {showAllAspects && <td>{renderMatrixCell(row, 'experimental_setup', data.matrix_rows)}</td>}
                      <td>{renderMatrixCell(row, 'evaluation_metrics', data.matrix_rows)}</td>
                      {showAllAspects && <td>{renderMatrixCell(row, 'results_summary', data.matrix_rows)}</td>}
                      {showAllAspects && <td>{renderMatrixCell(row, 'key_findings', data.matrix_rows)}</td>}
                      {showAllAspects && <td>{renderMatrixCell(row, 'limitations', data.matrix_rows)}</td>}
                      {showAllAspects && <td>{renderMatrixCell(row, 'future_directions', data.matrix_rows)}</td>}
                      <td>{renderMatrixCell(row, 'topics', data.matrix_rows)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card" style={{ marginTop: 16 }}>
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
                    <span className="badge badge-pattern">{(pair.similarity_score * 100).toFixed(1)}% cosine similarity</span>
                  </div>
                ))}
              </>
            )}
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
