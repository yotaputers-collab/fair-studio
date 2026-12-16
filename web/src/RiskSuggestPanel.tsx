import { useEffect, useState } from 'react';
import { ApiError, AuthError, dismissRiskCandidate, draftRiskCandidate, listRiskCandidates, suggestRisks } from './api';
import { Card } from './components';
import type { RiskCandidate, ScenarioDetail } from './types';

interface Props {
  projectId: string;
  canEdit: boolean;
  onDrafted: (d: ScenarioDetail) => void;
  onUseName: (name: string) => void;
  onSessionEnded: () => void;
}

const REL_TEXT = { high: 'High', medium: 'Medium', low: 'Low' } as const;

/** The AI can propose risks worth assessing. A person drafts one into a scenario, or dismisses it. */
export default function RiskSuggestPanel({ projectId, canEdit, onDrafted, onUseName, onSessionEnded }: Props) {
  const [candidates, setCandidates] = useState<RiskCandidate[]>([]);
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [reason, setReason] = useState<number | null>(null);
  const [own, setOwn] = useState('');
  const [busy, setBusy] = useState<'' | 'ask' | 'draft'>('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const fail = (e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  };

  async function load() {
    try { setCandidates(await listRiskCandidates()); } catch (e) { fail(e); }
  }
  useEffect(() => {
    let alive = true;
    listRiskCandidates().then((r) => { if (alive) setCandidates(r); }).catch((e) => { if (alive) fail(e); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function ask() {
    setError(''); setMessage(''); setBusy('ask');
    try {
      const out = await suggestRisks(projectId);
      setCandidates(out.candidates);
      setMessage(out.candidates.length > 0 ? 'The AI proposed risks to assess. Read the reason before you draft one.'
        : 'The AI proposed no new risk. Read its notes, or describe a risk in your own words.');
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  async function draft(ids: number[]) {
    const open = candidates.filter((c) => ids.includes(c.id) && c.status === 'new');
    if (open.length === 0) { setMessage('Choose at least one new suggestion first.'); return; }
    setError(''); setMessage(''); setBusy('draft');
    try {
      let last: ScenarioDetail | null = null;
      for (const c of open) last = await draftRiskCandidate(c.id, projectId);
      setChosen(new Set());
      await load();
      if (last) { setMessage(`Drafted ${last.code}. Check its values in the Estimate step.`); onDrafted(last); }
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  async function dismiss(id: number) {
    setError(''); setMessage('');
    try { await dismissRiskCandidate(id); setReason(null); await load(); }
    catch (e) { fail(e); }
  }

  const toggle = (id: number) => setChosen((old) => {
    const next = new Set(old);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const selected = reason === null ? null : candidates.find((c) => c.id === reason) ?? null;
  const fresh = candidates.filter((c) => c.status === 'new');

  return (
    <Card>
      <div className="head">
        <div>
          <h3>Which risks should we assess?</h3>
          <p className="mu">The AI reads your context, assets, control library and register, then proposes risks.
            A person drafts each one. Nothing enters the register by itself.</p>
        </div>
        <button className="btn pri" onClick={() => void ask()} disabled={!canEdit || busy !== ''}>
          {busy === 'ask' ? 'The AI is working…' : 'Ask the AI which risks to assess'}
        </button>
      </div>
      {error && <div role="alert" className="err block">{error}</div>}
      {message && <p role="status" className="note">{message}</p>}

      {fresh.length > 0 && (
        <div className="split">
          <div>
            <table>
              <thead><tr><th /><th>Risk</th><th>Relevance</th><th>Reason</th></tr></thead>
              <tbody>
                {fresh.map((c) => (
                  <tr key={c.id}>
                    <td><input type="checkbox" aria-label={`Choose ${c.name}`} checked={chosen.has(c.id)} onChange={() => toggle(c.id)} /></td>
                    <td><b>{c.name}</b><div className="mu small">{c.asset || 'Asset not named'}{c.actor ? ` · ${c.actor}` : ''}</div></td>
                    <td><span className={`pill conf-${c.relevance === 'high' ? 'low' : c.relevance === 'low' ? 'high' : 'medium'}`}>{REL_TEXT[c.relevance]}</span></td>
                    <td><button className="link" onClick={() => setReason(c.id)}>Why this one</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="row wrap">
              <button className="btn pri" onClick={() => void draft([...chosen])} disabled={!canEdit || busy !== '' || chosen.size === 0}>
                {busy === 'draft' ? 'Drafting…' : `Draft selected${chosen.size ? ` (${chosen.size})` : ''}`}
              </button>
            </p>
          </div>
          <div className="reason">
            {selected ? (
              <>
                <h4>{selected.name}</h4>
                <p className="mu small">{selected.description || 'No description given.'}</p>
                <dl>
                  <dt>Control gap</dt><dd>{selected.control_gap || 'none found'}</dd>
                  <dt>Regulator</dt><dd>{selected.regulator || 'none found'}</dd>
                  <dt>Overlap</dt><dd>{selected.overlap_code ? `Already in your register as ${selected.overlap_code}.` : (selected.overlap || 'none found')}</dd>
                  <dt>What the AI filled</dt><dd>{selected.fills.length ? selected.fills.join(', ') : 'none found'}</dd>
                  <dt>What it still needs</dt><dd>{selected.needs.length ? selected.needs.join(', ') : 'none found'}</dd>
                  <dt>Ranges (min / likely / max)</dt>
                  <dd className="small">{(['tef', 'vuln', 'primary', 'secondary'] as const).map((k) => (
                    <div key={k}>{k}: {selected.ranges[k].join(' / ')}</div>))}</dd>
                </dl>
                <p className="row wrap">
                  <button className="btn pri" onClick={() => void draft([selected.id])} disabled={!canEdit || busy !== ''}>
                    {selected.overlap_code ? 'Draft it anyway' : 'Draft this risk'}
                  </button>
                  <button className="btn" onClick={() => void dismiss(selected.id)} disabled={!canEdit || busy !== ''}>Dismiss</button>
                </p>
              </>
            ) : (
              <p className="mu small">Select “Why this one” to see the asset, the control gap, the regulator, the overlap check and what the AI still needs.</p>
            )}
          </div>
        </div>
      )}
      {fresh.length === 0 && <p className="mu small">No new suggestions. Ask the AI, or describe a risk below.</p>}

      <div className="inline-ctl">
        <label htmlFor="own-risk">Describe a risk in your own words</label>
        <input id="own-risk" value={own} onChange={(e) => setOwn(e.target.value)} placeholder="For example: a supplier leaks customer records" />
        <button className="btn" disabled={!canEdit || !own.trim()} onClick={() => { onUseName(own.trim()); setOwn(''); }}>Draft</button>
      </div>
      <p className="mu small">“Draft” with your own words fills the name on this page. It does not save anything until you choose Save.</p>
    </Card>
  );
}
