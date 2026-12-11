import { useEffect, useMemo, useState } from 'react';
import { ApiError, AuthError, acceptAiValue, acceptSuggestion, listSuggestions, rejectSuggestion, suggestInputs } from './api';
import { Card } from './components';
import { amountText, pctText } from './format';
import type { FactorKey, ScenarioSuggestion } from './types';
import { EditorDraft, FACTORS } from './validation';

const UNIT: Record<FactorKey, string> = { tef: 'times a year', vuln: '%', primary: '₦', secondary: '₦' };
const HELP: Record<FactorKey, string> = {
  tef: 'How many times a year this could happen.',
  vuln: 'How likely each attempt is to succeed.',
  primary: 'Direct cost each time it succeeds, for example fraud losses and response.',
  secondary: 'Knock-on cost each time, for example fines, customer loss and legal costs.',
};
const ORIGIN_TEXT: Record<string, string> = { analyst: 'Your input', ai_accepted: 'AI-suggested, accepted by you',
  ai_unreviewed: 'AI-suggested, not reviewed yet' };
const CONF_TEXT = { high: 'High', medium: 'Medium', low: 'Low' };

function valueText(kind: 'count' | 'percent' | 'amount', x: number): string {
  return kind === 'percent' ? `${pctText(x)}%` : kind === 'amount' ? amountText(x) : String(+x.toFixed(4));
}

interface Props {
  scenarioId: string | null;
  draft: EditorDraft;
  dirty: boolean;
  canEdit: boolean;
  roleLabel: string;
  origin: Record<string, string>;
  err: (key: string) => string | undefined;
  setFactor: (key: FactorKey, index: number, value: string) => void;
  warnings: string[];
  onReload: () => Promise<void>;
  onSessionEnded: () => void;
  goProposals?: () => void;
}

/** Step 3: the four risk ranges, the AI's suggestion for each one, and the basis behind it. */
export default function EstimateStep({ scenarioId, draft, dirty, canEdit, roleLabel, origin, err, setFactor, warnings,
                                      onReload, onSessionEnded, goProposals }: Props) {
  const [suggestions, setSuggestions] = useState<ScenarioSuggestion[]>([]);
  const [open, setOpen] = useState<FactorKey | null>(null);
  const [busy, setBusy] = useState<'' | 'ask' | 'accept' | 'reject'>('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const fail = (e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  };

  async function load() {
    if (!scenarioId) { setSuggestions([]); return; }
    try { setSuggestions(await listSuggestions(scenarioId)); } catch (e) { fail(e); }
  }

  useEffect(() => {
    let alive = true;
    if (!scenarioId) { setSuggestions([]); return; }
    listSuggestions(scenarioId).then((r) => { if (alive) setSuggestions(r); }).catch((e) => { if (alive) fail(e); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenarioId]);

  const byFactor = useMemo(() => new Map(suggestions.map((s) => [s.factor, s])), [suggestions]);
  const pending = suggestions.filter((s) => s.status === 'pending');
  const reviewed = pending.filter((s) => s.confidence !== 'low');
  const low = pending.filter((s) => s.confidence === 'low');
  const blocked = !scenarioId ? 'Save this scenario first. The AI needs the saved scenario before it can suggest values.'
    : dirty ? 'Save your changes before you use AI suggestions. Accepting a suggestion replaces the saved numbers.'
    : !canEdit ? `Your role (${roleLabel}) cannot accept AI suggestions.`
    : '';

  async function ask() {
    if (!scenarioId) return;
    setError(''); setMessage(''); setBusy('ask');
    try {
      const out = await suggestInputs(scenarioId, 'inputs');
      setSuggestions(out.inputs);
      setMessage(out.inputs.length > 0 ? 'The AI gave a new suggestion for each input. Check the basis before you accept.'
        : 'The AI gave no usable suggestion. Read its notes, or enter your own numbers.');
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  async function decide(s: ScenarioSuggestion, approve: boolean) {
    setError(''); setMessage(''); setBusy(approve ? 'accept' : 'reject');
    try {
      await (approve ? acceptSuggestion(s.id) : rejectSuggestion(s.id));
      setOpen(null);
      await onReload();
      await load();
      setMessage(approve ? `Accepted the AI range for ${labelOf(s.factor)}.` : `Rejected the AI range for ${labelOf(s.factor)}.`);
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  async function acceptValue(k: FactorKey) {
    if (!scenarioId) return;
    setError(''); setMessage(''); setBusy('accept');
    try {
      await acceptAiValue(scenarioId, k);
      await onReload();
      setMessage(`Accepted the AI value for ${labelOf(k)}. It is now your value in this scenario.`);
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  async function acceptAll() {
    if (reviewed.length === 0) { setMessage('No pending suggestion has high or medium confidence.'); return; }
    setError(''); setMessage(''); setBusy('accept');
    try {
      for (const s of reviewed) await acceptSuggestion(s.id);
      await onReload();
      await load();
      setMessage(`Accepted ${reviewed.length} reviewed suggestion${reviewed.length === 1 ? '' : 's'}. Low-confidence suggestions are still waiting.`);
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  const shown = (k: FactorKey) => {
    const s = byFactor.get(k);
    return s ? s : null;
  };
  const openSuggestion = open ? shown(open) : null;

  return (
    <>
      <Card>
        <h2>How big, how often?</h2>
        <p className="mu">For each item give a low, a most likely and a high value. Best guesses are fine; better evidence comes later.</p>
        <div className="row wrap">
          <button className="btn pri" onClick={() => void ask()} disabled={busy !== '' || !!blocked}>{busy === 'ask' ? 'The AI is working…' : 'Ask the AI to suggest values'}</button>
          <button className="btn" onClick={() => void acceptAll()} disabled={busy !== '' || !!blocked || reviewed.length === 0}>Accept all reviewed</button>
          <button className="btn" onClick={() => { document.getElementById('tef-0')?.focus(); setMessage('Type your own numbers in the Your range column.'); }} disabled={!canEdit}>Add my own data</button>
        </div>
        {blocked && <p className="warn">{blocked}</p>}
        {error && <div role="alert" className="err block">{error}</div>}
        {message && <p role="status" className="note">{message}</p>}
        {busy === 'ask' && <p className="mu small">This can take up to a minute.</p>}

        <table className="sug">
          <thead>
            <tr><th>Factor</th><th>Your range</th><th>AI suggestion</th><th>Confidence</th><th>Basis</th><th>Actions</th></tr>
          </thead>
          <tbody>
            {FACTORS.map((f) => {
              const s = shown(f.key);
              const o = ORIGIN_TEXT[origin[f.key] ?? 'analyst'] ?? origin[f.key];
              return (
                <tr key={f.key}>
                  <td>
                    <b>{f.label}</b> <small className="mu">({UNIT[f.key]})</small>
                    <div className="mu small">{HELP[f.key]}</div>
                  </td>
                  <td>
                    <div className="range3">
                      {['Minimum', 'Most likely', 'Maximum'].map((c, i) => (
                        <div key={c}>
                          <label htmlFor={`${f.key}-${i}`} className="small">{c}</label>
                          <input id={`${f.key}-${i}`} inputMode="decimal" value={draft[f.key][i]}
                            onChange={(e) => setFactor(f.key, i, e.target.value)}
                            aria-invalid={!!err(`${f.key}.${i}`)} aria-describedby={`${f.key}-${i}-e`} />
                          {err(`${f.key}.${i}`) && <div id={`${f.key}-${i}-e`} role="alert" className="err">{err(`${f.key}.${i}`)}</div>}
                        </div>
                      ))}
                    </div>
                    <div className="mu small">Origin: {o}</div>
                  </td>
                  <td>
                    {s ? <>{valueText(f.kind, s.min)} / {valueText(f.kind, s.likely)} / {valueText(f.kind, s.max)}
                      {s.status !== 'pending' && <div className="mu small">{s.status === 'accepted' ? 'Accepted' : 'Rejected'}</div>}</>
                      : <span className="mu">No suggestion yet.</span>}
                  </td>
                  <td>
                    {s ? <span className={`pill conf-${s.confidence}`}>{CONF_TEXT[s.confidence]}</span> : <span className="mu">—</span>}
                  </td>
                  <td>
                    {s ? <button className="link" onClick={() => setOpen(f.key)}>View basis</button> : <span className="mu">—</span>}
                  </td>
                  <td className="actions">
                    <button className="btn" onClick={() => document.getElementById(`${f.key}-0`)?.focus()} disabled={!canEdit}>Edit</button>
                    {origin[f.key] === 'ai_unreviewed' && (
                      <button className="btn" onClick={() => void acceptValue(f.key)} disabled={busy !== '' || !!blocked}>Accept value</button>
                    )}
                    {s && s.status === 'pending' && (
                      <>
                        <button className="btn pri" onClick={() => void decide(s, true)} disabled={busy !== '' || !!blocked}>Accept</button>
                        <button className="btn" onClick={() => void decide(s, false)} disabled={busy !== '' || !canEdit}>Reject</button>
                      </>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        {low.length > 0 && (
          <p className="warn">Low confidence on {low.map((s) => labelOf(s.factor)).join(', ')}.
            {' '}The AI did not find enough evidence. Add your own data, or find a source, before you accept.</p>
        )}
        {pending.length > 0 && <p className="mu small">{pending.length} suggestion{pending.length === 1 ? '' : 's'} waiting for your decision.</p>}
        {suggestions.length > 0 && (
          <p className="note">The AI never saves a value. Accept or reject each one.
            {goProposals && <> Any formal change it proposed also waits on the <button className="link" onClick={goProposals}>AI proposals</button> page.</>}
          </p>
        )}
        {vWarnings(warnings)}
      </Card>

      {openSuggestion && (
        <aside className="drawer" role="dialog" aria-label={`Basis for ${labelOf(openSuggestion.factor)}`}>
          <div className="head">
            <h3>Basis: {labelOf(openSuggestion.factor)}</h3>
            <button className="link" onClick={() => setOpen(null)}>Close</button>
          </div>
          <table>
            <tbody>
              <tr><th>Suggested range</th><td>{rangeText(openSuggestion)}</td></tr>
              <tr><th>Confidence</th><td><span className={`pill conf-${openSuggestion.confidence}`}>{CONF_TEXT[openSuggestion.confidence]}</span></td></tr>
              <tr><th>Method</th><td>{openSuggestion.method || 'none given'}</td></tr>
              <tr><th>Gap</th><td>{openSuggestion.gap || 'none found'}</td></tr>
              <tr><th>Sources</th><td>
                {openSuggestion.sources.length === 0 ? 'none found' : (
                  <ul className="plain-list">
                    {openSuggestion.sources.map((b, i) => (
                      <li key={i}>
                        <b>{b.reference}</b> <span className="mu small">({b.source_type}{b.retrieved_at ? `, read ${b.retrieved_at}` : ''})</span>
                        {b.note && <div className="mu small">{b.note}</div>}
                        {b.url.startsWith('http') && <div className="small"><a className="link" href={b.url} target="_blank" rel="noopener">View source</a></div>}
                      </li>
                    ))}
                  </ul>
                )}
              </td></tr>
              <tr><th>Decided</th><td>{openSuggestion.status === 'pending' ? 'Not yet' : `${openSuggestion.status}${openSuggestion.decided_by ? ` by ${openSuggestion.decided_by}` : ''}`}</td></tr>
            </tbody>
          </table>
          <p className="mu small">The AI never saves a value. A person accepts or rejects every one.</p>
        </aside>
      )}
    </>
  );
}

function labelOf(k: FactorKey): string {
  return FACTORS.find((f) => f.key === k)?.label ?? k;
}

function rangeText(s: ScenarioSuggestion): string {
  const f = FACTORS.find((x) => x.key === s.factor);
  if (!f) return `${s.min} / ${s.likely} / ${s.max}`;
  return [s.min, s.likely, s.max].map((v) => valueText(f.kind, v)).join(' / ');
}

function vWarnings(w: string[]) {
  return w.map((x) => <div key={x} className="warn">{x}</div>);
}
