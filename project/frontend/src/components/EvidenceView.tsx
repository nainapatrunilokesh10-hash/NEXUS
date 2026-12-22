import { FormEvent, useEffect, useState } from 'react';
import { api } from '../api';
import type { EvidenceAskResponse, EvidenceListResponse, PaperSummary } from '../types';
import { EpistemicBadge } from './Badge';

export function EvidenceView({ papers }: { papers: PaperSummary[] }) {
  const [paperId, setPaperId] = useState<string>('');
  const [fieldName, setFieldName] = useState<string>('');
  const [epistemicType, setEpistemicType] = useState<string>('');
  const [search, setSearch] = useState<string>('');
  const [list, setList] = useState<EvidenceListResponse | null>(null);

  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState<EvidenceAskResponse | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadEvidence() {
    setError(null);
    try {
      const res = await api.listEvidence({
        paperId: paperId ? Number(paperId) : undefined,
        fieldName: fieldName || undefined,
        epistemicType: epistemicType || undefined,
        search,
      });
      setList(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load evidence.');
    }
  }

  useEffect(() => {
    loadEvidence();
  }, [paperId, fieldName, epistemicType]);

  async function handleAsk(e: FormEvent) {
    e.preventDefault();
    if (question.trim().length < 3) return;
    setAsking(true);
    setError(null);
    try {
      const res = await api.askEvidence(question.trim(), 5);
      setAnswer(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Question failed.');
    } finally {
      setAsking(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Evidence Explorer & Grounded Q&A</h2>
          <p>Ask questions strictly backed by cited passages from your uploaded PDFs, or filter all evidence records.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <h3>Ask an Evidence-Grounded Question</h3>
        <form onSubmit={handleAsk} className="row">
          <input
            className="input"
            style={{ flex: 1, minWidth: 260 }}
            placeholder="e.g., Which datasets were used for climate forecasting?"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button className="btn btn-primary" type="submit" disabled={asking}>
            {asking ? 'Searching...' : 'Ask NEXUS'}
          </button>
        </form>

        {answer && (
          <div style={{ marginTop: 14 }}>
            <div className={`alert ${answer.grounded ? 'alert-info' : 'alert-warn'}`}>
              <div className="row" style={{ marginBottom: 6 }}>
                <EpistemicBadge type={answer.epistemic_type} />
                <span className="badge badge-neutral">mode: {answer.mode}</span>
              </div>
              <div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.6 }}>{answer.answer}</div>
              <div className="small muted" style={{ marginTop: 8 }}>{answer.limitations_note}</div>
            </div>
            {answer.citations.map((c, idx) => (
              <div key={idx} className="passage-box">
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <strong>{c.paper_title} — {c.section_name}</strong>
                  <span className="badge badge-neutral">
                    p.{c.page_number ?? '?'} · score {c.score.toFixed(2)}
                  </span>
                </div>
                <div className="muted small" style={{ marginTop: 4 }}>{c.snippet}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card">
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
          <h3 style={{ margin: 0 }}>Evidence Records ({list?.total ?? 0})</h3>
          <div className="row">
            <select
              className="select"
              style={{ width: 200 }}
              value={paperId}
              onChange={(e) => setPaperId(e.target.value)}
            >
              <option value="">All papers</option>
              {papers.map((p) => (
                <option key={p.id} value={p.id}>{p.title || p.original_filename}</option>
              ))}
            </select>
            <select
              className="select"
              style={{ width: 170 }}
              value={fieldName}
              onChange={(e) => setFieldName(e.target.value)}
            >
              <option value="">All fields</option>
              <option value="abstract">Abstract</option>
              <option value="research_problem">Research problem</option>
              <option value="methodology">Methodology</option>
              <option value="algorithm">Algorithm</option>
              <option value="dataset">Dataset</option>
              <option value="evaluation_metric">Metric</option>
              <option value="key_finding">Key finding</option>
              <option value="limitation">Limitation</option>
              <option value="future_direction">Future direction</option>
            </select>
            <select
              className="select"
              style={{ width: 180 }}
              value={epistemicType}
              onChange={(e) => setEpistemicType(e.target.value)}
            >
              <option value="">All epistemic types</option>
              <option value="extracted_fact">Extracted Fact</option>
              <option value="cross_paper_pattern">Cross-Paper Pattern</option>
              <option value="ai_interpretation">AI Interpretation</option>
              <option value="future_hypothesis">Future Hypothesis</option>
            </select>
            <input
              className="input"
              style={{ width: 200 }}
              placeholder="Filter text..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <button className="btn btn-sm" onClick={loadEvidence}>Apply</button>
          </div>
        </div>

        {list && Object.keys(list.counts_by_epistemic_type).length > 0 && (
          <div className="row" style={{ marginBottom: 12 }}>
            {Object.entries(list.counts_by_epistemic_type).map(([type, count]) => (
              <span key={type} className="badge badge-neutral">
                {type.replace(/_/g, ' ')}: {count}
              </span>
            ))}
          </div>
        )}

        {!list || list.items.length === 0 ? (
          <div className="empty-state">No evidence passages match the current filter.</div>
        ) : (
          list.items.map((ev) => (
            <div key={ev.id} className="passage-box" style={{ marginBottom: 10 }}>
              <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
                <div>
                  <strong>{ev.paper_title}</strong>{' '}
                  <span className="muted small">· {ev.field_name.replace(/_/g, ' ')}</span>
                </div>
                <div className="row">
                  <EpistemicBadge type={ev.epistemic_type} />
                  <span className="badge badge-neutral">p.{ev.page_number ?? '?'}</span>
                </div>
              </div>
              <div className="small"><strong>Claim:</strong> {ev.claim}</div>
              <div className="muted small" style={{ marginTop: 4 }}>{ev.passage}</div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
