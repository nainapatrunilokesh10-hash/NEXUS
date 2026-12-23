import { useRef, useState } from 'react';
import { api } from '../api';
import type { BatchUploadResponse, PaperDetail, PaperSummary } from '../types';
import { StatusBadge } from './Badge';

interface Props {
  papers: PaperSummary[];
  onRefresh: () => Promise<void>;
  onOpenDna: (paperId: number) => void;
}

export function PapersView({ papers, onRefresh, onOpenDna }: Props) {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [uploading, setUploading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [uploadSummary, setUploadSummary] = useState<BatchUploadResponse | null>(null);
  const [selected, setSelected] = useState<PaperDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const filtered = papers.filter((p) => {
    if (statusFilter && p.status !== statusFilter) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      (p.title || '').toLowerCase().includes(q) ||
      p.original_filename.toLowerCase().includes(q) ||
      (p.abstract || '').toLowerCase().includes(q)
    );
  });

  async function loadDemo() {
    setDemoLoading(true);
    setError(null);
    setInfo(null);
    try {
      const res = await api.loadDemoPapers();
      setInfo(res.message);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load demo corpus.');
    } finally {
      setDemoLoading(false);
    }
  }

  async function handleFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setUploading(true);
    setError(null);
    setUploadSummary(null);
    try {
      const res = await api.uploadPapers(files);
      setUploadSummary(res);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  }

  async function viewDetail(paperId: number) {
    setError(null);
    try {
      const detail = await api.getPaper(paperId);
      setSelected(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load paper.');
    }
  }

  async function reprocess(paperId: number) {
    setBusyId(paperId);
    setError(null);
    try {
      const updated = await api.reprocessPaper(paperId);
      setSelected(updated);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Reprocess failed.');
    } finally {
      setBusyId(null);
    }
  }

  async function remove(paperId: number) {
    if (!confirm('Delete this paper and its extracted data permanently?')) return;
    setBusyId(paperId);
    setError(null);
    try {
      await api.deletePaper(paperId);
      if (selected?.id === paperId) setSelected(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Paper Library & Upload</h2>
          <p>Upload multiple PDFs, inspect extracted page-referenced sections, reprocess, or remove papers.</p>
        </div>
        <div className="row">
          <button className="btn" onClick={loadDemo} disabled={demoLoading}>
            {demoLoading ? 'Loading Demo...' : 'Load Demo Corpus'}
          </button>
          <button className="btn btn-primary" onClick={() => fileRef.current?.click()} disabled={uploading}>
            {uploading ? 'Uploading...' : 'Select PDF Files'}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {info && <div className="alert alert-success">{info}</div>}

      <div className="card">
        <input
          ref={fileRef}
          type="file"
          accept=".pdf,application/pdf"
          multiple
          hidden
          onChange={(e) => handleFiles(e.target.files)}
        />
        <div
          className="upload-zone"
          onClick={() => fileRef.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            handleFiles(e.dataTransfer.files);
          }}
        >
          <strong>{uploading ? 'Processing uploaded PDFs...' : 'Drop PDF files here or click to browse'}</strong>
          <div className="muted small" style={{ marginTop: 6 }}>
            Supports batch uploads with automatic SHA-256 deduplication, validation, and section detection.
          </div>
        </div>

        {uploadSummary && (
          <div className="alert alert-info" style={{ marginTop: 14, marginBottom: 0 }}>
            <strong>Batch complete:</strong> {uploadSummary.uploaded_count} uploaded,{' '}
            {uploadSummary.duplicate_count} duplicate, {uploadSummary.rejected_count} rejected,{' '}
            {uploadSummary.failed_count} failed.
            <ul style={{ margin: '8px 0 0 18px', padding: 0 }}>
              {uploadSummary.results.map((r, i) => (
                <li key={i} className="small">
                  <strong>{r.filename}</strong>: {r.outcome} — {r.message}
                  {r.auto_analysis_completed && (
                    <span className="muted">
                      {' '}· Auto-analyzed &amp; compared against {r.auto_compared_count ?? 0} existing paper(s).
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="card">
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
          <h3 style={{ margin: 0 }}>Uploaded Papers ({filtered.length})</h3>
          <div className="row">
            <select
              className="select"
              style={{ width: 150 }}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="completed">Completed</option>
              <option value="queued">Queued</option>
              <option value="failed">Failed</option>
            </select>
            <input
              className="input"
              style={{ maxWidth: 260 }}
              placeholder="Search title, filename, abstract..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="empty-state">No matching papers found.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Title / File</th>
                  <th>Year</th>
                  <th>Pages</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>
                        {p.title || p.original_filename}{' '}
                        {p.is_demo && <span className="badge badge-hypothesis">demo</span>}
                      </div>
                      <div className="muted small">
                        {p.original_filename} · {(p.file_size_bytes / 1024).toFixed(1)} KB
                      </div>
                    </td>
                    <td>{p.publication_year || '—'}</td>
                    <td>{p.page_count}</td>
                    <td><StatusBadge status={p.status} /></td>
                    <td>
                      <div className="row">
                        <button className="btn btn-sm" onClick={() => viewDetail(p.id)}>
                          Sections
                        </button>
                        <button className="btn btn-sm btn-primary" onClick={() => onOpenDna(p.id)}>
                          DNA
                        </button>
                        <button
                          className="btn btn-sm"
                          disabled={busyId === p.id}
                          onClick={() => reprocess(p.id)}
                        >
                          Reprocess
                        </button>
                        <button
                          className="btn btn-sm btn-danger"
                          disabled={busyId === p.id}
                          onClick={() => remove(p.id)}
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selected && (
        <div className="card">
          <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0 }}>{selected.title || selected.original_filename}</h3>
              <div className="muted small">
                {selected.authors.length ? selected.authors.join(', ') : 'Authors not extracted'} ·{' '}
                {selected.page_count} page(s) · {selected.sections.length} section(s)
              </div>
            </div>
            <button className="btn btn-sm" onClick={() => setSelected(null)}>
              Close
            </button>
          </div>
          {selected.sections.map((sec) => (
            <div key={sec.id} className="passage-box" style={{ marginBottom: 10 }}>
              <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
                <strong style={{ textTransform: 'capitalize' }}>
                  {sec.section_name.replace(/_/g, ' ')}
                </strong>
                <span className="badge badge-neutral">
                  p.{sec.page_start ?? '?'}–{sec.page_end ?? '?'} ({sec.char_count} chars)
                </span>
              </div>
              <div style={{ whiteSpace: 'pre-wrap' }}>{sec.content}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
