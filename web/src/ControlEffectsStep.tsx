import { useEffect, useMemo, useState } from 'react';
import {
  ApiError, AuthError, acceptControlEffect, attachControlEvidence, detachControlEvidence,
  getOrgContext, listControlEffects, listEvidence, rejectControlEffect, suggestInputs,
} from './api';
import type { EvidenceRow } from './api';
import { Card } from './components';
import { STATUS_LABEL } from './example';
import { parsePercent, pctText, pctTrim } from './format';
import { reductionsFor } from './controls';
import type { Applied } from './controls';
import type { Control, ControlEffect, EffectSuggestion, LinkOut } from './types';
import type { LinkDraft } from './validation';

const ORIGIN_TEXT: Record<string, string> = { analyst: 'Your value', ai_accepted: 'AI-suggested, accepted by you' };
const EFFECT_LABEL = { tef: 'Fewer attempts', vuln: 'Fewer successes', lm: 'Smaller loss' } as const;
const CONF_TEXT = { high: 'High', medium: 'Medium', low: 'Low' } as const;

interface Props {
  scenarioId: string | null; draft: { controls: LinkDraft[] }; dirty: boolean; canEdit: boolean; roleLabel: string;
  library: Control[]; partialCoverage: number; err: (key: string) => string | undefined;
  onSetLink: (controlId: string, patch: Partial<LinkDraft>) => void;
  onToggle: (controlId: string, on: boolean) => void;
  onReload: () => Promise<void>; onSessionEnded: () => void; goLibrary: () => void; goProposals?: () => void;
}

/** Step 4: the controls in this scenario, the effect each one has here, the basis behind it and its sources. */
export default function ControlEffectsStep({ scenarioId, draft, dirty, canEdit, roleLabel, library, partialCoverage,
                                           err, onSetLink, onToggle, onReload, onSessionEnded, goLibrary, goProposals }: Props) {
  const [effects, setEffects] = useState<ControlEffect[]>([]);
  const [regulations, setRegulations] = useState('');
  const [evidence, setEvidence] = useState<EvidenceRow[]>([]);
  const [basis, setBasis] = useState<string | null>(null);
  const [attaching, setAttaching] = useState<string | null>(null);
  const [busy, setBusy] = useState<{ id: string; task: 'ask' | 'decide' } | null>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const fail = (e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  };

  useEffect(() => {
    let alive = true;
    if (!scenarioId) { setEffects([]); return; }
    listControlEffects(scenarioId).then((r) => { if (alive) setEffects(r); }).catch((e) => { if (alive) fail(e); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenarioId]);

  useEffect(() => {
    // The regulator line in the basis panel comes from the organisation context.
    let alive = true;
    getOrgContext().then((c) => { if (alive) setRegulations(c.regulations); })
      .catch(() => { /* the basis says "none found" */ });
    return () => { alive = false; };
  }, []);

  const byControl = useMemo(() => new Map(effects.map((e) => [e.control_id, e])), [effects]);
  const linked = new Set(draft.controls.map((l) => l.control_id));
  const addable = library.filter((c) => !c.archived && !linked.has(c.id));
  const blocked = !scenarioId ? 'Save this scenario first. The AI needs the saved scenario before it can suggest effects.'
    : dirty ? 'Save your changes before you ask the AI or accept an effect. Saving first keeps the numbers you see.'
    : !canEdit ? `Your role (${roleLabel}) cannot accept AI effects.`
    : '';

  async function ask(controlId: string) {
    if (!scenarioId) return;
    setError(''); setMessage(''); setBusy({ id: controlId, task: 'ask' });
    try {
      const out = await suggestInputs(scenarioId, 'control_effect', controlId);
      setEffects(out.control_effects.length ? out.control_effects : await listControlEffects(scenarioId));
      setMessage('The AI gave an effect. Check the basis before you accept it.');
    } catch (e) { fail(e); }
    finally { setBusy(null); }
  }

  async function decide(s: EffectSuggestion, approve: boolean) {
    setError(''); setMessage(''); setBusy({ id: s.control_id, task: 'decide' });
    try {
      const rows = approve ? await acceptControlEffect(s.id) : await rejectControlEffect(s.id);
      setEffects(rows);
      if (approve) await onReload();
      setMessage(approve ? 'Accepted the AI effect. The simulation will use it after you save and run.'
        : 'Rejected the AI effect. The value did not change.');
    } catch (e) { fail(e); }
    finally { setBusy(null); }
  }

  async function openEvidence(controlId: string) {
    setError('');
    setAttaching(controlId);
    try { setEvidence(await listEvidence()); } catch (e) { fail(e); }
  }

  async function attach(controlId: string, evidenceId: string) {
    if (!scenarioId) return;
    setError('');
    try {
      const rows = await attachControlEvidence(scenarioId, controlId, evidenceId);
      setEffects((all) => all.map((e) => (e.control_id === controlId ? { ...e, evidence: rows } : e)));
      setMessage('Source attached to this control.');
    } catch (e) { fail(e); }
  }

  async function detach(controlId: string, evidenceId: string) {
    if (!scenarioId) return;
    setError('');
    try {
      const rows = await detachControlEvidence(scenarioId, controlId, evidenceId);
      setEffects((all) => all.map((e) => (e.control_id === controlId ? { ...e, evidence: rows } : e)));
    } catch (e) { fail(e); }
  }

  // The effect table reads the saved link first. A control that is not saved yet uses its library value, so the
  // combined line already matches what the engine will use.
  const applied: Applied[] = draft.controls.flatMap((l) => {
    const e = byControl.get(l.control_id);
    const c = library.find((x) => x.id === l.control_id);
    if (!e && !c) return [];
    const pick = (typed: string, base: number) => (typed.trim() === '' ? base : parsePercent(typed) ?? base);
    const base = e ? e.default : { tef: c!.tef_red, vuln: c!.vuln_red, lm: c!.lm_red };
    return [{ tef: pick(l.tef, base.tef), vuln: pick(l.vuln, base.vuln), lm: pick(l.lm, base.lm),
              status: e ? e.status : c!.status, coverage: e ? e.coverage : c!.coverage }];
  });
  const current = reductionsFor(applied, partialCoverage, 'current');
  const proposed = reductionsFor(applied, partialCoverage, 'proposed');
  const basisRow = basis ? byControl.get(basis) : undefined;

  return (
    <>
      <Card>
        <h2>What protects you today?</h2>
        <p className="mu">Each control removes part of the risk in this scenario. Leave a value blank to use the library value.
          A value you type here applies to this scenario only.</p>
        {blocked && <p className="warn">{blocked}</p>}
        {error && <div role="alert" className="err block">{error}</div>}
        {message && <p role="status" className="note">{message}</p>}

        {draft.controls.length === 0 ? (
          <p className="note">No controls linked yet. <button className="btn" onClick={goLibrary}>Open the control library</button></p>
        ) : (
          <table className="sug effects">
            <thead><tr><th>Control</th><th>Status</th><th>TEF</th><th>Vuln</th><th>LM</th><th>Basis</th><th>Actions</th></tr></thead>
            <tbody>
              {draft.controls.map((l) => {
                const e = byControl.get(l.control_id);
                const c = e ?? library.find((x) => x.id === l.control_id);
                if (!c) return null;
                const s = e?.suggestion ?? null;
                const rowBusy = busy?.id === l.control_id;
                const base = e ? e.effective : { tef: c.tef_red ?? 0, vuln: c.vuln_red ?? 0, lm: c.lm_red ?? 0 };
                return (
                  <tr key={l.control_id}>
                    <td>
                      <b>{c.code}</b> {c.name}
                      <div className="mu small">Origin: {ORIGIN_TEXT[e?.origin ?? 'analyst'] ?? e?.origin}</div>
                      {e && e.evidence && e.evidence.length > 0 && (
                        <div className="chips">
                          {e.evidence.map((ev) => <span key={ev.id} className="chip" title={ev.title}>{ev.title}</span>)}
                        </div>
                      )}
                    </td>
                    <td><span className={`pill st-${c.status}`}>{STATUS_LABEL[c.status]}</span></td>
                    {(['tef', 'vuln', 'lm'] as const).map((k) => (
                      <td key={k}>
                        <input inputMode="decimal" aria-label={`${EFFECT_LABEL[k]} for ${c.code}, in percent`}
                          value={l[k]} placeholder={pctText(base[k])}
                          onChange={(ev) => onSetLink(l.control_id, { [k]: ev.target.value })}
                          aria-invalid={!!err(`controls.${draft.controls.findIndex((x) => x.control_id === l.control_id)}.${k}`)} />
                        <div className="mu small">Now {pctTrim(base[k])}</div>
                        {s && s.status === 'pending' && <div className="mu small">AI: {pctTrim(s[k])}</div>}
                      </td>
                    ))}
                    <td>
                      {s || e ? <button className="link" onClick={() => setBasis(l.control_id)}>View basis</button> : <span className="mu">—</span>}
                    </td>
                    <td className="actions">
                      <button className="btn" disabled={!!blocked || rowBusy} onClick={() => void ask(l.control_id)}>
                        {rowBusy && busy?.task === 'ask' ? 'Asking…' : 'Ask AI'}
                      </button>
                      {s && s.status === 'pending' && (
                        <>
                          <button className="btn pri" disabled={!!blocked || rowBusy} onClick={() => void decide(s, true)}>Accept</button>
                          <button className="btn" disabled={rowBusy || !canEdit} onClick={() => void decide(s, false)}>Reject</button>
                        </>
                      )}
                      <button className="btn" disabled={!canEdit || !scenarioId} onClick={() => void openEvidence(l.control_id)}>Attach evidence</button>
                      <button className="btn" disabled={!canEdit} onClick={() => onToggle(l.control_id, false)}>Remove</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}

        {addable.length > 0 && canEdit && (
          <p className="inline-ctl">
            <label htmlFor="add-control">Add a control from your library</label>
            <select id="add-control" value="" onChange={(ev) => { if (ev.target.value) onToggle(ev.target.value, true); }}>
              <option value="">Choose a control…</option>
              {addable.map((c) => <option key={c.id} value={c.id}>{c.code} {c.name}</option>)}
            </select>
          </p>
        )}

        {applied.length > 0 && (
          <div className="note"><b>Combined effect.</b> Today: fewer attempts {pctTrim(current.tef)}, fewer successes {pctTrim(current.vuln)},
            smaller loss {pctTrim(current.lm)}. With every control fully in place: {pctTrim(proposed.tef)}, {pctTrim(proposed.vuln)}, {pctTrim(proposed.lm)}.
            <div className="mu small">These three numbers combine as 1 − (1 − r1)(1 − r2) …, so two controls that each remove half the risk leave a quarter.</div>
          </div>
        )}
        <p className="mu small">The AI never changes a value. A person accepts each effect, and only for this scenario.
          {goProposals && <> A change to the library itself waits on the <button className="link" onClick={goProposals}>AI proposals</button> page.</>}</p>
      </Card>

      {basis && basisRow && (
        <aside className="drawer" role="dialog" aria-label={`Basis for ${basisRow.code}`}>
          <div className="head">
            <h3>Basis: {basisRow.code} {basisRow.name}</h3>
            <button className="link" onClick={() => setBasis(null)}>Close</button>
          </div>
          <table>
            <tbody>
              <tr><th>Effect now</th><td>{effectText(basisRow)}</td></tr>
              <tr><th>Library value</th><td>{[pctTrim(basisRow.default.tef), pctTrim(basisRow.default.vuln), pctTrim(basisRow.default.lm)].join(' / ')}</td></tr>
              <tr><th>Standard</th><td>{basisRow.code} {basisRow.name} <span className="mu small">(your control library)</span></td></tr>
              <tr><th>Regulator</th><td>{regulations || 'none found'}</td></tr>
              {basisRow.suggestion ? (
                <>
                  <tr><th>AI effect</th><td>{[pctTrim(basisRow.suggestion.tef), pctTrim(basisRow.suggestion.vuln), pctTrim(basisRow.suggestion.lm)].join(' / ')}</td></tr>
                  <tr><th>Confidence</th><td><span className={`pill conf-${basisRow.suggestion.confidence}`}>{CONF_TEXT[basisRow.suggestion.confidence]}</span></td></tr>
                  <tr><th>Method</th><td>{basisRow.suggestion.method || 'none given'}</td></tr>
                  <tr><th>Gap</th><td>{basisRow.suggestion.gap || 'none found'}</td></tr>
                  <tr><th>Sources</th><td>
                    {basisRow.suggestion.sources.length === 0 ? 'none found' : (
                      <ul className="plain-list">
                        {basisRow.suggestion.sources.map((b, i) => (
                          <li key={i}><b>{b.reference}</b> <span className="mu small">({b.source_type})</span>
                            {b.note && <div className="mu small">{b.note}</div>}
                            {b.url.startsWith('http') && <div className="small"><a className="link" href={b.url} target="_blank" rel="noopener">View source</a></div>}
                          </li>
                        ))}
                      </ul>
                    )}
                  </td></tr>
                  <tr><th>Decided</th><td>{basisRow.suggestion.status === 'pending' ? 'Not yet'
                    : `${basisRow.suggestion.status}${basisRow.suggestion.decided_by ? ` by ${basisRow.suggestion.decided_by}` : ''}`}</td></tr>
                </>
              ) : (
                <tr><th>AI effect</th><td>No suggestion yet. Use “Ask AI” to get one.</td></tr>
              )}
              <tr><th>Attached sources</th><td>{basisRow.evidence && basisRow.evidence.length > 0
                ? basisRow.evidence.map((ev) => ev.title).join(', ') : 'none found'}</td></tr>
            </tbody>
          </table>
          <p className="mu small">The AI suggests. You decide. An accepted effect applies to this scenario only, never to the library.</p>
        </aside>
      )}

      {attaching && (
        <aside className="drawer" role="dialog" aria-label="Attach a source">
          <div className="head">
            <h3>Attach a source</h3>
            <button className="link" onClick={() => setAttaching(null)}>Close</button>
          </div>
          <p className="mu small">Pick a source for this control in this scenario. The source stays in the evidence library.</p>
          {evidence.length === 0 ? <p className="mu">The evidence library is empty.</p> : (
            <table>
              <tbody>
                {evidence.map((ev) => {
                  const already = (byControl.get(attaching)?.evidence ?? []).some((x) => x.id === ev.id);
                  return (
                    <tr key={ev.id}>
                      <td><b>{ev.title}</b><div className="mu small">{ev.publisher ?? ''} {ev.year ?? ''}</div></td>
                      <td className="actions">
                        {already
                          ? <button className="btn" onClick={() => void detach(attaching, ev.id)}>Remove</button>
                          : <button className="btn pri" onClick={() => void attach(attaching, ev.id)}>Attach</button>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </aside>
      )}
    </>
  );
}

function effectText(e: LinkOut | ControlEffect): string {
  const eff = e.effective;
  return [pctTrim(eff.tef), pctTrim(eff.vuln), pctTrim(eff.lm)].join(' / ');
}
