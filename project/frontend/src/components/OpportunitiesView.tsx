import { useEffect, useState } from 'react';
import { api } from '../api';
import type { OpportunityDiscoveryResponse, SuggestionListResponse } from '../types';
import { EpistemicBadge } from './Badge';

export function OpportunitiesView() {
  const [opps, setOpps] = useState<OpportunityDiscoveryResponse | null>(null);
  const [suggestions, setSuggestions] = useState<SuggestionListResponse | null>(null);
  const [busy, setBusy] = useState<'opp' | 'sug' | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.listOpportunities().then(setOpps).catch(() => null);
    api.listSuggestions().then(setSuggestions).catch(() => null);
  }, []);

  async function discover() {
    setBusy('opp');
    setError(null);
    try {
      const res = await api.discoverOpportunities();
      setOpps(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Opportunity discovery failed.');
    } finally {
      setBusy(null);
    }
  }

  async function generate() {
    setBusy('sug');
    setError(null);
    try {
      const res = await api.generateSuggestions();
      setSuggestions(res);
      const latestOpps = await api.listOpportunities();
      setOpps(latestOpps);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Suggestion generation failed.');
    } finally {
      setBusy(null);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Opportunities & Research Hypotheses</h2>
          <p>Discover underrepresented areas inside your corpus and generate grounded future research directions.</p>
        </div>
        <div className="row">
          <button className="btn" disabled={busy !== null} onClick={discover}>
            {busy === 'opp' ? 'Discovering...' : 'Discover Opportunities'}
          </button>
          <button className="btn btn-primary" disabled={busy !== null} onClick={generate}>
            {busy === 'sug' ? 'Generating...' : 'Generate Hypotheses'}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="alert alert-warn">
        <span className="small">
          All findings below are strictly scoped to your uploaded PDF collection and are not proven global research gaps.
        </span>
      </div>

      <div className="card">
        <h3>Corpus Opportunities ({opps?.total_opportunities ?? 0})</h3>
        {!opps || opps.opportunities.length === 0 ? (
          <div className="empty-state">
            Click <strong>Discover Opportunities</strong> to analyze your uploaded papers.
          </div>
        ) : (
          opps.opportunities.map((o) => (
            <div key={o.id} className="passage-box" style={{ marginBottom: 12 }}>
              <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
                <strong>{o.title}</strong>
                <div className="row">
                  <span className="badge badge-neutral">{o.category.replace(/_/g, ' ')}</span>
                  <span className="badge badge-neutral">confidence: {o.confidence}</span>
                  <EpistemicBadge type={o.epistemic_type} />
                </div>
              </div>
              <div className="small">{o.reason_for_identification}</div>
              <div className="small" style={{ marginTop: 6 }}>
                <strong>Suggested Direction:</strong> {o.suggested_direction}
              </div>
              <div className="small muted" style={{ marginTop: 6 }}>
                Supporting papers: {o.supporting_paper_titles.join(', ') || '—'}
              </div>
            </div>
          ))
        )}
      </div>

      <div className="card">
        <h3>Future Research Hypotheses ({suggestions?.total_suggestions ?? 0})</h3>
        {!suggestions || suggestions.suggestions.length === 0 ? (
          <div className="empty-state">
            Click <strong>Generate Hypotheses</strong> to turn opportunities into concrete research questions.
          </div>
        ) : (
          suggestions.suggestions.map((s) => (
            <div
              key={s.id}
              className="passage-box"
              style={{ borderLeftColor: 'var(--purple)', marginBottom: 12 }}
            >
              <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
                <strong>{s.title}</strong>
                <div className="row">
                  <span className="badge badge-neutral">{s.suggestion_type.replace(/_/g, ' ')}</span>
                  <EpistemicBadge type={s.epistemic_type} />
                </div>
              </div>
              <div className="small"><strong>Research Question:</strong> {s.research_question}</div>
              <div className="small muted" style={{ marginTop: 5 }}>{s.rationale}</div>
              <div className="row" style={{ marginTop: 8 }}>
                {s.proposed_methods.map((m) => <span key={m} className="tag">{m}</span>)}
                {s.proposed_datasets.map((d) => <span key={d} className="tag">{d}</span>)}
              </div>
              <div className="small muted" style={{ marginTop: 6 }}>
                Requires human validation: {s.requires_human_validation ? 'Yes' : 'No'} ·{' '}
                Papers: {s.supporting_paper_titles.join(', ') || '—'}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
