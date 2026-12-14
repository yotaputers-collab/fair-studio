import { FormEvent, useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, createRiskProject, deleteRiskProject, listRiskProjects, updateRiskProject } from './api';
import { Card, ErrorText } from './components';
import { amountText, naira, parseAmount } from './format';
import type { RiskProject } from './types';

interface Props { canEdit: boolean; onOpen: (id: string) => void; onChanged: () => void; onSessionEnded: () => void }

/**
 * Risk projects. Each project is one complete risk assessment, with a name and a year.
 * A person saves every value. The trends report groups the projects by year.
 */
export default function RiskProjectsPage({ canEdit, onOpen, onChanged, onSessionEnded }: Props) {
  const [rows, setRows] = useState<RiskProject[] | null>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [fieldError, setFieldError] = useState('');
  const [busy, setBusy] = useState(false);
  const [editId, setEditId] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [score, setScore] = useState('');
  const [note, setNote] = useState('');

  const load = useCallback(async () => {
    try {
      setRows(await listRiskProjects());
    } catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }, [onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  function resetForm() {
    setEditId(null); setName(''); setYear(String(new Date().getFullYear())); setScore(''); setNote('');
    setFieldError('');
  }

  function startEdit(p: RiskProject) {
    setEditId(p.id); setName(p.name); setYear(String(p.year)); setScore(amountText(p.risk_score)); setNote(p.note);
    setMessage(''); setFieldError('');
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setMessage(''); setFieldError('');
    const title = name.trim();
    if (!title) { setFieldError('Give the project a name.'); return; }
    const y = Number(year);
    if (!Number.isInteger(y) || y < 2000 || y > 2100) { setFieldError('Enter a year from 2000 to 2100.'); return; }
    const value = parseAmount(score);
    if (value === null) { setFieldError('Enter an amount such as 30m. This is the yearly loss from the dashboard.'); return; }
    setBusy(true);
    try {
      if (editId) {
        await updateRiskProject(editId, { name: title, year: y, risk_score: value, note: note.trim() });
        setMessage(`The project "${title}" is updated.`);
      } else {
        await createRiskProject({ name: title, year: y, risk_score: value, note: note.trim() });
        setMessage(`The project "${title}" is saved for ${y}.`);
      }
      resetForm();
      await load();
      onChanged();
    } catch (err) {
      if (err instanceof AuthError) { onSessionEnded(); return; }
      setFieldError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  async function remove(p: RiskProject) {
    if (!window.confirm(`Delete the project "${p.name}"? This cannot be undone.`)) return;
    setMessage(''); setFieldError('');
    try {
      await deleteRiskProject(p.id);
      if (editId === p.id) resetForm();
      setMessage(`The project "${p.name}" is deleted.`);
      await load();
      onChanged();
    } catch (err) {
      if (err instanceof AuthError) { onSessionEnded(); return; }
      setError(err instanceof ApiError ? err.message : 'Could not delete the project. Please try again.');
    }
  }

  return (
    <>
      <div className="head"><div><h1>Risk projects</h1>
        <p className="mu">Each project is one complete risk assessment, with its own scenarios, control library and risk register. Give it a name and a year. The trends report compares the projects across the years.</p></div></div>
      {error && <div role="alert" className="err block">{error}</div>}

      {rows === null ? <p className="mu">Loading…</p> : rows.length === 0 ? (
        <Card><h3>No project is recorded yet</h3>
          <p className="mu">Create the first project below. Use the average yearly loss that the dashboard shows, and write what changed.</p></Card>
      ) : (
        <Card>
          <h3>{rows.length} project{rows.length === 1 ? '' : 's'}</h3>
          <table>
            <thead><tr><th>Name</th><th>Year</th><th>Risk score</th><th>Why</th><th>Saved by</th><th>Actions</th></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td><b>{p.name}</b></td>
                  <td>{p.year}</td>
                  <td>{naira(p.risk_score)}</td>
                  <td>{p.note || <span className="mu">No reason recorded</span>}</td>
                  <td>{p.created_by || '—'}</td>
                  <td>
                    <button type="button" className="btn pri" onClick={() => onOpen(p.id)}>Open</button>
                    {canEdit && <>{' '}
                      <button type="button" className="btn" onClick={() => startEdit(p)}>Edit</button>{' '}
                      <button type="button" className="btn" onClick={() => void remove(p)}>Delete</button>
                    </>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {canEdit ? (
        <Card>
          <h3>{editId ? 'Edit the project' : 'New project'}</h3>
          <p className="mu small">A person saves each project. The AI never writes one.</p>
          {message && <div role="status" className="note">{message}</div>}
          <form onSubmit={submit} aria-label={editId ? 'Edit a risk project' : 'Create a risk project'}>
            <div className="triple">
              <div><label htmlFor="rp-name">Project name</label>
                <input id="rp-name" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="e.g. 2026 annual review" /></div>
              <div><label htmlFor="rp-year">Year</label>
                <input id="rp-year" inputMode="numeric" value={year} onChange={(e) => setYear(e.target.value)} /></div>
            </div>
            <div><label htmlFor="rp-score">Risk score (₦ a year)</label>
              <input id="rp-score" value={score} onChange={(e) => setScore(e.target.value)} placeholder="e.g. 30m" /></div>
            <div><label htmlFor="rp-note">Why is it at this level?</label>
              <textarea id="rp-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={3}
                placeholder="For example: we closed two gaps in access control, and the phishing risk fell." /></div>
            <ErrorText id="rp-e" text={fieldError} />
            <button className="btn pri" type="submit" disabled={busy}>{busy ? 'Saving…' : editId ? 'Save changes' : 'Save project'}</button>
            {editId && <>{' '}<button type="button" className="btn" onClick={resetForm} disabled={busy}>Cancel</button></>}
          </form>
        </Card>
      ) : (
        <Card><p className="mu">Analysts and admins can create projects. You can read them.</p></Card>
      )}
    </>
  );
}
