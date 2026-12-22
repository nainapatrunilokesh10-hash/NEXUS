import type { EpistemicType } from '../types';

const LABELS: Record<EpistemicType, { text: string; cls: string }> = {
  extracted_fact: { text: 'Extracted Fact', cls: 'badge-fact' },
  cross_paper_pattern: { text: 'Cross-Paper Pattern', cls: 'badge-pattern' },
  ai_interpretation: { text: 'AI Interpretation', cls: 'badge-interpretation' },
  future_hypothesis: { text: 'Future Hypothesis', cls: 'badge-hypothesis' },
};

export function EpistemicBadge({ type }: { type: EpistemicType }) {
  const meta = LABELS[type] || { text: type, cls: 'badge-neutral' };
  return <span className={`badge ${meta.cls}`}>{meta.text}</span>;
}

export function StatusBadge({ status }: { status: string }) {
  const cls =
    status === 'completed' || status === 'ok'
      ? 'badge-fact'
      : status === 'failed' || status === 'degraded'
        ? 'badge-interpretation'
        : 'badge-pattern';
  return <span className={`badge ${cls}`}>{status.replace(/_/g, ' ')}</span>;
}
