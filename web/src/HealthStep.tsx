import { useEffect, useState } from 'react';
import { ApiError, AuthError, getHealth, submitScenario } from './api';
import { Card } from './components';
import { naira } from './format';
import type { Health, HealthCheck, SavedRun } from './types';

interface Props {
  scenarioId: string | null; version?: number; status: string; canEdit: boolean; roleLabel: string; dirty: boolean;
  result: SavedRun | null;
  onSave: () => Promise<unknown>; onReload: () => Promise<void>; onSessionEnded: () => void;
  goLibrary: () => void; goStep: (n: number) => void;
}

const STATUS_TEXT: Record<string, string> = {
  draft: 'Draft: only your organisation can see it.',
  in_review: 'Waiting for a reviewer.',
  approved: 'Approved.',
  changes_requested: 'The reviewer asked for changes.',
  rejected: 'Rejected by the reviewer.',
};
const CHECK_PILL = { fix: 'Fix', warn: 'Warn', ok: 'OK' } as const;
const ACTION_TEXT = { review: 'Review now', controls: 'Attach a source', library: 'Open the library' } as const;

/** Step 6: deterministic health checks and the decision to submit the scenario for review. */
export default function HealthStep({ scenarioId, version, status, canEdit, roleLabel, dirty, result,
                                    onSave, onReload, onSessionEnded, goLibrary, goStep }: Props) {
  const [health, setHealth] = useState<Health | null>(null);
  const [busy, setBusy] = useState<'' | 'save' | 'submit'>('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const fail = (e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  };

  async function load() {
    if (!scenarioId) { setHealth(null); return; }
    try { setHealth(await getHealth(scenarioId)); } catch (e) { fail(e); }
  }
  useEffect(() => {
    let alive = true;
    if (!scenarioId) { setHealth(null); return; }
    getHealth(scenarioId).then((h) => { if (alive) setHealth(h); }).catch((e) => { if (alive) fail(e); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenarioId, version, status]);

  function fix(c: HealthCheck) {
    if (c.action === 'review') goStep(1);
    else if (c.action === 'controls') goStep(2);
    else if (c.action === 'library') goLibrary();
  }

  async function saveDraft() {
    setError(''); setMessage(''); setBusy('save');
    try { const out = await onSave(); if (out) { await load(); setMessage('Draft saved.'); } }
    catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  async function submit() {
    if (!scenarioId) return;
    setError(''); setMessage(''); setBusy('submit');
    try {
      await submitScenario(scenarioId);
      await onReload();
      await load();
      setMessage('Sent for review. A reviewer can now decide.');
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  const fixes = health?.checks.filter((c) => c.status === 'fix') ?? [];
  const canSubmit = !!health?.ready && canEdit && !dirty && status === 'draft' && busy === '';

  return (
    <>
      <Card>
        <h2>Health checks</h2>
        <p className="mu">Code runs these checks on the saved scenario. The same numbers always give the same result.
          Fix items must be cleared before you submit.</p>
        {error && <div role="alert" className="err block">{error}</div>}
        {message && <p role="status" className="note">{message}</p>}
        {!scenarioId ? <p className="note">Save this scenario first. The checks need a saved version.</p>
          : !health ? <p className="mu">Running the checks…</p> : (
            <table className="checks">
              <thead><tr><th>Check</th><th>Status</th><th>What to do</th></tr></thead>
              <tbody>
                {health.checks.map((c) => (
                  <tr key={c.key}>
                    <td><b>{c.title}</b><div className="mu small">{c.detail}</div></td>
                    <td><span className={`pill hf-${c.status}`}>{CHECK_PILL[c.status]}</span></td>
                    <td className="actions">
                      {c.action && <button className="btn" onClick={() => fix(c)}>{ACTION_TEXT[c.action]}</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
      </Card>

      <Card>
        <h3>What this result means</h3>
        {result ? (
          <p>The average year is {naira(result.results.current.mean)}. In a bad year (1 in 10) the loss is
            {' '}{naira(result.results.current.p90)}. <button className="link" onClick={() => goStep(3)}>See the full result</button></p>
        ) : (
          <p className="mu">No result yet. <button className="link" onClick={() => goStep(3)}>Run the simulation</button> to see what these numbers mean.</p>
        )}
      </Card>

      <Card>
        <h3>Ready to submit?</h3>
        {status !== 'draft' ? (
          <p>{STATUS_TEXT[status] ?? status}</p>
        ) : fixes.length > 0 ? (
          <p className="warn">{fixes.length} fix item{fixes.length === 1 ? '' : 's'} must be cleared first: {fixes.map((c) => c.title).join('; ')}.</p>
        ) : (
          <p>The checks found no fix item. Save the draft, then send it to a reviewer.</p>
        )}
        {dirty && <p className="warn">Save your changes before you submit. The reviewer sees the saved version.</p>}
        {!canEdit && <p className="warn">Your role ({roleLabel}) cannot submit a scenario.</p>}
        <div className="row wrap">
          {canEdit && <button className="btn" onClick={() => void saveDraft()} disabled={busy !== '' || !scenarioId}>{busy === 'save' ? 'Saving…' : 'Save draft'}</button>}
          {canEdit && status === 'draft' && (
            <button className="btn pri" onClick={() => void submit()} disabled={!canSubmit}>
              {busy === 'submit' ? 'Sending…' : 'Submit for review'}
            </button>
          )}
        </div>
        <p className="mu small">A reviewer opens the frozen version on the Risk register page and can approve, ask for changes or reject it.
          You cannot review your own scenario.</p>
      </Card>
    </>
  );
}
