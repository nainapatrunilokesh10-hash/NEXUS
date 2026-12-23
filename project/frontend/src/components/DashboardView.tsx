import { useEffect, useState } from 'react';
import { api } from '../api';
import type { HealthResponse, PaperSummary } from '../types';
import { StatusBadge } from './Badge';

interface Props {
  papers: PaperSummary[];
  onRefreshPapers: () => Promise<void>;
  onNavigate: (tab: string) => void;
}

export function DashboardView({ papers, onRefreshPapers, onNavigate }: Props) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  async function runAction(label: string, fn: () => Promise<string>) {
    setBusy(label);
    setMsg(null);
    setError(null);
    try {
      const summary = await fn();
      setMsg(summary);
      await onRefreshPapers();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Action failed.');
    } finally {
      setBusy(null);
    }
  }

  const completed = papers.filter((p) => p.status === 'completed').length;
  const totalPages = papers.reduce((acc, p) => acc + p.page_count, 0);
  const analyzed = papers.filter((p) => p.extraction_mode !== null).length;

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Research Workspace</h2>
          <p>Overview of your uploaded corpus, pipeline capabilities, and quick analysis workflows.</p>
        </div>
        <button className="btn btn-primary" onClick={() => onNavigate('papers')}>
          Upload PDFs
        </button>
      </div>

      {msg && <div className="alert alert-success">{msg}</div>}
      {error && <div className="alert alert-error">{error}</div>}

      <div className="grid-4" style={{ marginBottom: 16 }}>
        <div className="stat-card">
          <div className="stat-label">Uploaded Papers</div>
          <div className="stat-value">{papers.length}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Extracted & Ready</div>
          <div className="stat-value">{completed}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">DNA Fingerprints</div>
          <div className="stat-value">{analyzed}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Total Pages</div>
          <div className="stat-value">{totalPages}</div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Quick Pipeline Actions</h3>
          <p className="muted small" style={{ marginTop: 0 }}>
            Run full scientific analysis across every uploaded paper in one click.
          </p>
          <div className="row">
            <button
              className="btn"
              disabled={busy !== null}
              onClick={() =>
                runAction('demo', async () => {
                  const r = await api.loadDemoPapers();
                  return r.message;
                })
              }
            >
              {busy === 'demo' ? 'Loading Demo...' : 'Load Demo Corpus'}
            </button>
            <button
              className="btn btn-primary"
              disabled={busy !== null || papers.length === 0}
              onClick={() =>
                runAction('analyze', async () => {
                  const r = await api.analyzeAllPapers();
                  return `Analyzed ${r.processed_count} paper(s) (LLM: ${r.llm_count}, Heuristic: ${r.heuristic_count}, Skipped: ${r.skipped_count}).`;
                })
              }
            >
              {busy === 'analyze' ? 'Analyzing...' : 'Analyze All Papers'}
            </button>
            <button
              className="btn"
              disabled={busy !== null || papers.length === 0}
              onClick={() =>
                runAction('embeddings', async () => {
                  const r = await api.runEmbeddings();
                  return `Embedded ${r.papers_embedded} paper(s) and created ${r.relationships_created} relationship(s) via ${r.backend}.`;
                })
              }
            >
              {busy === 'embeddings' ? 'Embedding...' : 'Rebuild Similarity'}
            </button>
            <button
              className="btn"
              disabled={busy !== null || papers.length === 0}
              onClick={() =>
                runAction('opps', async () => {
                  const r = await api.discoverOpportunities();
                  return `Discovered ${r.total_opportunities} corpus-scoped opportunity signal(s).`;
                })
              }
            >
              {busy === 'opps' ? 'Discovering...' : 'Discover Opportunities'}
            </button>
            <button
              className="btn"
              disabled={busy !== null || papers.length === 0}
              onClick={() =>
                runAction('sug', async () => {
                  const r = await api.generateSuggestions();
                  return `Generated ${r.total_suggestions} future research hypothesis suggestion(s).`;
                })
              }
            >
              {busy === 'sug' ? 'Generating...' : 'Generate Hypotheses'}
            </button>
            <button
              className="btn"
              disabled={busy !== null || papers.length === 0}
              onClick={() =>
                runAction('export-md', async () => {
                  await api.exportReport('markdown');
                  return 'Downloaded nexus-report.md.';
                })
              }
            >
              Export Markdown
            </button>
            <button
              className="btn"
              disabled={busy !== null || papers.length === 0}
              onClick={() =>
                runAction('export-json', async () => {
                  await api.exportReport('json');
                  return 'Downloaded nexus-report.json.';
                })
              }
            >
              Export JSON
            </button>
          </div>
        </div>

        <div className="card">
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
            <h3 style={{ margin: 0 }}>Backend Health & Capabilities</h3>
            {health && <StatusBadge status={health.status} />}
          </div>
          {!health ? (
            <p className="muted small">Checking backend status...</p>
          ) : (
            <div className="small" style={{ lineHeight: 1.9 }}>
              <div><strong>Version:</strong> {health.version} ({health.environment})</div>
              <div><strong>Database:</strong> {health.database_dialect} ({health.database_connected ? 'connected' : 'disconnected'})</div>
              <div><strong>Extraction Mode:</strong> {health.capabilities.llm_provider}</div>
              <div><strong>Embeddings:</strong> {health.capabilities.embedding_backend}</div>
              <div><strong>Graph Engine:</strong> {health.capabilities.graph_backend}</div>
              <div><strong>PDF Parser:</strong> {health.capabilities.pdf_parser_installed ? 'installed' : 'missing'}</div>
              <div><strong>OCR Available:</strong> {health.capabilities.ocr_binary_available ? 'yes' : 'no (optional)'}</div>
            </div>
          )}
        </div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
          <h3 style={{ margin: 0 }}>Recent Papers</h3>
          <button className="btn btn-sm" onClick={() => onNavigate('papers')}>
            Manage All
          </button>
        </div>
        <div className="muted small" style={{ marginBottom: 10 }}>
          <strong>Extraction Mode (Mode):</strong> shows <em>how</em> each paper&apos;s Research DNA fields were extracted —{' '}
          <code>heuristic</code> (deterministic local rule-based extraction),{' '}
          <code>llm</code> (AI model extraction when <code>LLM_PROVIDER</code> is configured), or{' '}
          <code>pending</code> (not yet analyzed).
        </div>
        {papers.length === 0 ? (
          <div className="empty-state">
            No papers uploaded yet. Go to <strong>Paper Library</strong> to upload one or more PDFs.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Pages</th>
                  <th>Status</th>
                  <th title="Engine used to extract Research DNA fields: heuristic (local rules), llm (configured AI provider), or pending (not analyzed yet).">
                    Extraction Mode
                  </th>
                </tr>
              </thead>
              <tbody>
                {papers.slice(0, 6).map((p) => {
                  const mode = p.extraction_mode || 'pending';
                  const modeMeaning =
                    mode === 'llm'
                      ? 'Extracted using configured LLM provider'
                      : mode === 'heuristic'
                        ? 'Extracted using deterministic local rule-based NLP'
                        : 'Analysis not yet run for this paper';
                  return (
                    <tr key={p.id}>
                      <td>{p.title || p.original_filename}</td>
                      <td>{p.page_count}</td>
                      <td><StatusBadge status={p.status} /></td>
                      <td>
                        <span className="badge badge-neutral" title={modeMeaning}>
                          {mode}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
