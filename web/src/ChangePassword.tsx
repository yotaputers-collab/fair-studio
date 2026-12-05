import { FormEvent, useState } from 'react';
import { ApiError, changePassword } from './api';

export default function ChangePassword({ forced, onDone, onCancel }: { forced: boolean; onDone: () => void; onCancel?: () => void }) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (next.length < 12) { setError('Use at least 12 characters for the new password.'); return; }
    if (next !== again) { setError('The two new passwords do not match.'); return; }
    setBusy(true); setError('');
    try { await changePassword(current, next); onDone(); }
    catch (err) { setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.'); }
    finally { setBusy(false); }
  }

  return (
    <form className="card narrow" onSubmit={submit} aria-label="Change password">
      <h2>{forced ? 'Choose your own password' : 'Change password'}</h2>
      {forced && <p className="mu">An administrator gave you a temporary password. Choose one only you know before you continue.</p>}
      <label htmlFor="cur">{forced ? 'Temporary password' : 'Current password'}</label>
      <input id="cur" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
      <label htmlFor="new">New password (at least 12 characters)</label>
      <input id="new" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
      <label htmlFor="again">Repeat the new password</label>
      <input id="again" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} />
      {error && <div role="alert" className="err block">{error}</div>}
      <p className="row">
        <button className="btn pri" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save new password'}</button>
        {!forced && onCancel && <button type="button" className="btn" onClick={onCancel}>Cancel</button>}
      </p>
    </form>
  );
}
