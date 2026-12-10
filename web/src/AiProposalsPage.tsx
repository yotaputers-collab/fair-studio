import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, approveAiChange, listAiChanges, rejectAiChange } from './api';
import type { AiChange } from './api';
import { Card } from './components';

interface Props { canEdit: boolean; onSessionEnded: () => void }

const FACTOR_LABEL: Record<string, string> = {
  tef: 'Event frequency', vuln: 'Vulnerability', primary: 'Primary loss', secondary: 'Secondary loss',
};

function num(v: unknown): string {
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v ?? '');
  return n < 1 ? n.toFixed(3) : n.toLocaleString();
}

function pct(value: unknown): string {
  const n = Number(value);
  return Number.isFinite(n) ? `${Math.round(n * 100)}%` : 'not set';
}

function range(value: unknown): string {
  return Array.isArray(value) && value.length === 3 ? value.map(num).join(' / ') : String(value ?? '');
}

function head(c: AiChange): { what: string; detail: string } {
  const a = c.args;
  if (c.tool === 'fair.propose_value') {
    const factor = String(a.factor ?? '');
    const conf = a.confidence ? ` (confidence: ${String(a.confidence)})` : '';
    return {
      what: `Change ${c.scenario_code || 'a scenario'}: ${FACTOR_LABEL[factor] ?? factor}`,
      detail: `New range (min / likely / max): ${range(a.value)}${conf}`,
    };
  }
  if (c.tool === 'control.propose_add') {
    return {
      what: `Add a control: ${String(a.code ?? '')} ${String(a.name ?? '')}`.trim(),
      detail: `Effect: fewer attempts ${pct(a.tef_red)}, fewer successes ${pct(a.vuln_red)}, smaller loss ${pct(a.lm_red)}`,
    };
  }
  if (c.tool === 'control.propose_change') {
    return {
      what: `Change the effect of a control`,
      detail: `New effect: fewer attempts ${pct(a.tef_red)}, fewer successes ${pct(a.vuln_red)}, smaller loss ${pct(a.lm_red)}`,
    };
  }
  if (c.tool === 'evidence.propose_add') {
    const bits = [a.publisher, a.year, a.source_type].filter(Boolean).map(String);
    return {
      what: `Add a source: ${String(a.title ?? 'no title')}`,
      detail: bits.join(' · ') + (a.url ? ` — ${String(a.url)}` : ''),
    };
  }
  return { what: c.tool, detail: '' };
}

const when = (iso: string) => new Date(iso).toLocaleString();

/** Analyst and admin page: decide on each change the AI proposed. Nothing is applied until a person approves. */
export default function AiProposalsPage({ canEdit, onSessionEnded }: Props) {
  const [rows, setRows] = useState<AiChange[] | null>(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try { setRows(await listAiChanges()); }
    catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }, [onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  function replace(c: AiChange) {
    setRows((old) => (old ?? []).map((r) => (r.id === c.id ? c : r)));
  }

  async function decide(c: AiChange, approve: boolean) {
    setError(''); setNote(''); setBusyId(c.id);
    try {
      const out = approve ? await approveAiChange(c.id) : await rejectAiChange(c.id);
      replace(out);
      setNote(approve ? 'Approved. The change is now applied.' : 'Rejected. Nothing was changed.');
    } catch (e) {
      if (e instanceof AuthError) onSessionEnded();
      else setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    } finally { setBusyId(null); }
  }

  const pending = (rows ?? []).filter((r) => r.status === 'pending');
  const decided = (rows ?? []).filter((r) => r.status !== 'pending');

  const table = (list: AiChange[], withButtons: boolean) => (
    <table>
      <thead>
        <tr><th>What the AI proposes</th><th>Details</th><th>Why</th><th>Proposed by</th>{withButtons && <th>Decision</th>}</tr>
      </thead>
      <tbody>
        {list.map((c) => {
          const h = head(c);
          return (
            <tr key={c.id}>
              <td><b>{h.what}</b>{c.status !== 'pending' && <div className="mu small">Decision: {c.status}{c.decided_by ? ` by ${c.decided_by}` : ''}</div>}</td>
              <td className="mu">{h.detail}</td>
              <td className="mu">{c.reason || 'No reason given.'}</td>
              <td className="mu">{c.proposed_by}<div className="small">{when(c.created_at)}</div></td>
              {withButtons && (
                <td className="row">
                  <button className="btn pri" type="button" disabled={!canEdit || busyId === c.id}
                    onClick={() => void decide(c, true)}>{busyId === c.id ? 'Saving…' : 'Approve'}</button>
                  <button className="btn" type="button" disabled={!canEdit || busyId === c.id}
                    onClick={() => void decide(c, false)}>Reject</button>
                </td>
              )}
            </tr>
          );
        })}
      </tbody>
    </table>
  );

  return (
    <>
      <div className="head"><div><h1>AI proposals</h1>
        <p className="mu">The AI suggests changes here. Nothing is applied until a person approves it. An analyst or an admin can decide.</p></div></div>
      {error && <div role="alert" className="err block">{error}</div>}
      {note && <div role="status" className="note">{note}</div>}
      {!canEdit && <p className="mu">Your role cannot approve changes. You can read the list.</p>}

      {rows === null ? <p className="mu">Loading…</p> : (
        <>
          <Card>
            <h3>Waiting for approval</h3>
            {pending.length === 0 ? <p className="mu">No proposals are waiting.</p> : table(pending, true)}
          </Card>
          <Card>
            <h3>Already decided</h3>
            {decided.length === 0 ? <p className="mu">Nothing has been decided yet.</p> : table(decided, false)}
          </Card>
        </>
      )}
    </>
  );
}
