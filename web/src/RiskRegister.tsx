import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, listScenarios, reviewScenario, submitScenario } from './api';
import { Card } from './components';
import type { Role, ScenarioRow } from './types';

interface Props { projectId: string; canEdit: boolean; role: Role; onOpen: (id: string) => void; onSessionEnded: () => void }

const STATUS_LABEL: Record<string, string> = {
  draft: 'Draft', in_review: 'In review', approved: 'Approved', changes_requested: 'Changes requested',
  rejected: 'Rejected', archived: 'Archived',
};

export default function RiskRegister({ projectId, canEdit, role, onOpen, onSessionEnded }: Props) {
  const [rows, setRows] = useState<ScenarioRow[] | null>(null);
  const [message, setMessage] = useState('');

  const fail = useCallback((e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setMessage(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  }, [onSessionEnded]);

  const load = useCallback(async () => {
    try { setRows(await listScenarios(projectId, false)); } catch (e) { fail(e); }
  }, [projectId, fail]);
  useEffect(() => { void load(); }, [load]);

  const canReview = role === 'reviewer' || role === 'admin';

  async function submit(id: string) {
    setMessage('');
    try { await submitScenario(id); setMessage('Sent for review.'); await load(); } catch (e) { fail(e); }
  }
  async function decide(id: string, decision: 'approved' | 'changes_requested' | 'rejected') {
    const comment = window.prompt('Comment for the analyst (optional):') ?? '';
    setMessage('');
    try { await reviewScenario(id, decision, comment); setMessage(`Decision saved: ${STATUS_LABEL[decision] ?? decision}.`); await load(); }
    catch (e) { fail(e); }
  }

  return (
    <>
      <div className="head"><div><h1>Risk register</h1>
        <p className="mu">Each scenario with its approval state. Analysts send a scenario to a reviewer. The reviewer approves it, asks for changes, or rejects it.</p></div></div>
      {message && <div role="status" className="note">{message}</div>}
      <Card>
        {rows === null ? <p className="mu">Loading…</p> : rows.length === 0 ? (
          <p className="mu">No scenarios yet. Add one under “Scenarios”.</p>
        ) : (
          <table>
            <thead><tr><th>Scenario</th><th>Status</th><th>Version</th><th>Last result</th><th>Actions</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><button className="link" onClick={() => onOpen(r.id)}><b>{r.code}</b> {r.name}</button></td>
                  <td><span className={`pill st-${r.status}`}>{STATUS_LABEL[r.status] ?? r.status}</span></td>
                  <td>{r.version}</td>
                  <td className="mu">{r.last_run ? (r.last_run.stale ? 'Out of date' : 'Up to date') : 'Not run yet'}</td>
                  <td className="actions">
                    {canEdit && r.status !== 'in_review' && r.status !== 'approved' && (
                      <button className="btn" onClick={() => submit(r.id)}>Submit for review</button>
                    )}
                    {canReview && r.status === 'in_review' && (
                      <>
                        <button className="btn pri" onClick={() => decide(r.id, 'approved')}>Approve</button>
                        <button className="btn" onClick={() => decide(r.id, 'changes_requested')}>Request changes</button>
                        <button className="btn" onClick={() => decide(r.id, 'rejected')}>Reject</button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}
