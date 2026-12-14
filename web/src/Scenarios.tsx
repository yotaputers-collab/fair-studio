import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, archiveScenario, duplicateScenario, listScenarios } from './api';
import { Card } from './components';
import { naira } from './format';
import ScenarioEditor from './ScenarioEditor';
import type { ScenarioRow } from './types';

interface Props {
  projectId: string; canEdit: boolean; roleLabel: string; initialOpen?: string | null; onSessionEnded: () => void;
  goLibrary: () => void; goProposals?: () => void;
}
type View = { kind: 'list' } | { kind: 'edit'; id: string | null; key: number };

export default function Scenarios({ projectId, canEdit, roleLabel, initialOpen, onSessionEnded, goLibrary, goProposals }: Props) {
  // initialOpen can name a scenario, or "new" when the dashboard asks for a new one.
  const [view, setView] = useState<View>(initialOpen
    ? { kind: 'edit', id: initialOpen === 'new' ? null : initialOpen, key: 0 }
    : { kind: 'list' });
  const [rows, setRows] = useState<ScenarioRow[] | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [message, setMessage] = useState('');

  const fail = useCallback((e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setMessage(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  }, [onSessionEnded]);

  const load = useCallback(async () => {
    try { setRows(await listScenarios(projectId, showArchived)); } catch (e) { fail(e); }
  }, [projectId, showArchived, fail]);
  useEffect(() => { if (view.kind === 'list') void load(); }, [load, view.kind]);

  const act = async (fn: () => Promise<unknown>, done: string) => {
    setMessage('');
    try { await fn(); setMessage(done); await load(); } catch (e) { fail(e); }
  };

  if (view.kind === 'edit') {
    return <ScenarioEditor key={view.key} projectId={projectId} scenarioId={view.id} canEdit={canEdit} roleLabel={roleLabel} goLibrary={goLibrary}
      onSessionEnded={onSessionEnded} goProposals={goProposals} onBack={() => setView({ kind: 'list' })} />;
  }
  return (
    <>
      <div className="head"><div><h1>Scenarios</h1><p className="mu">Each scenario is one way something could go wrong. Saved scenarios keep every version.</p></div>
        {canEdit && <button className="btn pri" onClick={() => setView({ kind: 'edit', id: null, key: Date.now() })}>+ New scenario</button>}</div>
      {message && <div role="status" className="note">{message}</div>}
      <label className="radio"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> Show archived</label>
      <Card>
        {rows === null ? <p className="mu">Loading…</p> : rows.length === 0 ? (
          <p className="mu">No scenarios yet.{canEdit ? ' Create your first one with “New scenario”.' : ''}</p>
        ) : (
          <table>
            <thead><tr><th>Scenario</th><th>Status</th><th>Last result (avg a year)</th><th>Version</th><th>Actions</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className={r.archived ? 'dim' : ''}>
                  <td><b>{r.code}</b> {r.name}{r.archived && <span className="pill tag"> Archived</span>}</td>
                  <td>{r.status}</td>
                  <td>{r.last_run?.residual != null ? naira(r.last_run.residual) : <span className="mu">Not run yet</span>}
                    {r.last_run?.stale && <div className="mu small">Out of date: changed since this run</div>}</td>
                  <td>{r.version}</td>
                  <td className="actions">
                    <button className="btn" onClick={() => setView({ kind: 'edit', id: r.id, key: Date.now() })} aria-label={`Open ${r.code}`}>{canEdit && !r.archived ? 'Open' : 'View'}</button>
                    {canEdit && !r.archived && <button className="btn" onClick={() => act(() => duplicateScenario(r.id), `Copied ${r.code}.`)} aria-label={`Duplicate ${r.code}`}>Duplicate</button>}
                    {canEdit && <button className="btn" onClick={() => act(() => archiveScenario(r.id, !r.archived), r.archived ? `Restored ${r.code}.` : `Archived ${r.code}.`)} aria-label={`${r.archived ? 'Restore' : 'Archive'} ${r.code}`}>{r.archived ? 'Restore' : 'Archive'}</button>}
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
