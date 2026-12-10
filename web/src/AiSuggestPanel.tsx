import { useState } from 'react';
import { ApiError, AuthError, suggestInputs, type AiSuggestResult, type SuggestFocus } from './api';
import { Card } from './components';

interface Props {
  scenarioId: string;
  focus: SuggestFocus;
  controlId?: string;
  title: string;
  intro: string;
  button?: string;
  canEdit: boolean;
  onSessionEnded: () => void;
  goProposals?: () => void;
}

function num(v: unknown): string {
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v ?? '');
  return n < 1 ? n.toFixed(3) : n.toLocaleString();
}

function valueText(value: unknown): string {
  if (Array.isArray(value) && value.length === 3) return value.map(num).join(' / ');
  if (value && typeof value === 'object') return Object.entries(value as Record<string, unknown>).map(([k, v]) => `${k} ${num(v)}`).join(', ');
  return String(value ?? '');
}

/** Ask the AI for one kind of suggestion, and show the basis in plain words. Used on several pages. */
export default function AiSuggestPanel({ scenarioId, focus, controlId, title, intro, button = 'Ask the AI',
  canEdit, onSessionEnded, goProposals }: Props) {
  const [out, setOut] = useState<AiSuggestResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function ask() {
    setError(''); setOut(null); setBusy(true);
    try {
      setOut(await suggestInputs(scenarioId, focus, controlId));
    } catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    } finally { setBusy(false); }
  }

  return (
    <Card>
      <h3>{title}</h3>
      <p className="mu">{intro}</p>
      {canEdit ? (
        <button className="btn pri" type="button" onClick={() => void ask()} disabled={busy || !scenarioId}>
          {busy ? 'The AI is working…' : button}
        </button>
      ) : (
        <p className="mu small">Your role cannot ask for AI suggestions.</p>
      )}
      {busy && <p className="mu small">This can take up to a minute.</p>}
      {error && <div role="alert" className="err block">{error}</div>}
      {out && out.messages.length > 0 && (
        <div className="note">{out.messages.map((m, i) => <p key={i}>{m}</p>)}</div>
      )}
      {out && out.suggestions.length > 0 && (
        <table>
          <thead><tr><th>What</th><th>Suggested value</th><th>Basis</th><th>Confidence</th></tr></thead>
          <tbody>
            {out.suggestions.map((s, i) => (
              <tr key={i}>
                <td>{s.target}</td>
                <td>{valueText(s.value)}</td>
                <td className="mu">
                  {s.basis.map((b) => b.reference).join('; ') || 'No basis given.'}
                  {s.gaps.length > 0 && <div className="small">Still missing: {s.gaps.join('; ')}</div>}
                  {s.basis.find((b) => b.url.startsWith('http')) && (
                    <div className="small"><a className="link" href={s.basis.find((b) => b.url.startsWith('http'))!.url}
                      target="_blank" rel="noopener">View source</a></div>
                  )}
                </td>
                <td><span className={`pill st-${['high', 'medium', 'low'].includes(s.confidence) ? s.confidence : 'low'}`}>{s.confidence}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {out && out.pending.length > 0 && (
        <p className="note">
          {out.pending.length} proposal{out.pending.length === 1 ? '' : 's'} waiting for a person to approve.{' '}
          {goProposals && <button className="btn" type="button" onClick={goProposals}>Go to AI proposals</button>}
        </p>
      )}
      {out && out.rejected.length > 0 && (
        <p className="mu small">
          {out.rejected.length} suggestion{out.rejected.length === 1 ? '' : 's'} had no proper basis and {out.rejected.length === 1 ? 'was' : 'were'} not used:{' '}
          {out.rejected.map((r) => `${r.target} — ${r.reason}`).join('; ')}
        </p>
      )}
      {out && out.denied.length > 0 && (
        <p className="mu small">
          Some steps were refused: {out.denied.map((d) => `${d.tool} — ${d.reason}`).join('; ')}
        </p>
      )}
      {out && !out.search_ready && (
        <p className="mu small">Web search is not set up, so the AI cannot cite web sources. An admin can add a Tavily key on the AI settings page.</p>
      )}
    </Card>
  );
}
