import { FormEvent, useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, addMember, listMembers, resetPassword, updateMember } from './api';
import { ErrorText, Card } from './components';
import type { Member, Role } from './types';

export const ROLE_LABEL: Record<Role, string> = { admin: 'Admin', analyst: 'Analyst', reviewer: 'Reviewer', viewer: 'Viewer' };
const ROLE_HELP: Record<Role, string> = {
  admin: 'Manages people and can run simulations.',
  analyst: 'Builds scenarios and runs simulations.',
  reviewer: 'Reviews and approves scenarios (coming soon).',
  viewer: 'Can view results only.',
};
const ROLES = Object.keys(ROLE_LABEL) as Role[];

export default function Members({ myUserId, onSessionEnded }: { myUserId: string; onSessionEnded: () => void }) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [message, setMessage] = useState('');
  const [form, setForm] = useState({ email: '', name: '', role: 'analyst' as Role, password: '' });
  const [formError, setFormError] = useState('');
  const [resetFor, setResetFor] = useState<string | null>(null);
  const [resetPw, setResetPw] = useState('');

  const fail = useCallback((e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return ''; }
    return e instanceof ApiError ? e.message : 'Something went wrong. Please try again.';
  }, [onSessionEnded]);

  const load = useCallback(async () => {
    try { setMembers(await listMembers()); } catch (e) { setMessage(fail(e)); }
  }, [fail]);
  useEffect(() => { void load(); }, [load]);

  async function change(id: string, patch: { role?: Role; is_active?: boolean }) {
    setMessage('');
    try { await updateMember(id, patch); await load(); } catch (e) { setMessage(fail(e)); await load(); }
  }

  async function add(e: FormEvent) {
    e.preventDefault(); setFormError(''); setMessage('');
    if (!form.email.trim()) { setFormError('Enter the person’s email address.'); return; }
    try {
      await addMember({ email: form.email.trim(), name: form.name.trim(), role: form.role, initial_password: form.password || undefined });
      setForm({ email: '', name: '', role: 'analyst', password: '' });
      await load();
    } catch (err) { setFormError(fail(err)); }
  }

  async function doReset(id: string) {
    setMessage('');
    try { await resetPassword(id, resetPw); setResetFor(null); setResetPw(''); setMessage('Password reset. The person must choose a new one when they next sign in.'); await load(); }
    catch (e) { setMessage(fail(e)); }
  }

  return (
    <>
      <h1>People</h1>
      <p className="mu">Everyone who can use this organisation, and what they are allowed to do.</p>
      {message && <div role="status" className="note">{message}</div>}
      <Card>
        <table>
          <thead><tr><th>Person</th><th>Role</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>
            {(members ?? []).map((m) => (
              <tr key={m.user_id}>
                <td>{m.name || m.email}{m.user_id === myUserId && <span className="pill done"> You</span>}<div className="mu small">{m.email}</div></td>
                <td>
                  <select aria-label={`Role for ${m.email}`} value={m.role} onChange={(e) => change(m.user_id, { role: e.target.value as Role })}>
                    {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                  </select>
                </td>
                <td>{m.is_active ? 'Active' : 'Switched off'}{m.must_change_password && <div className="mu small">Has not chosen a password yet</div>}</td>
                <td>
                  <button className="btn" onClick={() => change(m.user_id, { is_active: !m.is_active })}>{m.is_active ? 'Switch off' : 'Switch on'}</button>{' '}
                  <button className="btn" onClick={() => { setResetFor(resetFor === m.user_id ? null : m.user_id); setResetPw(''); }}>Reset password</button>
                  {resetFor === m.user_id && (
                    <div className="inline">
                      <label htmlFor={`rp-${m.user_id}`}>Temporary password (12+ characters)</label>
                      <input id={`rp-${m.user_id}`} type="text" autoComplete="off" value={resetPw} onChange={(e) => setResetPw(e.target.value)} />
                      <button className="btn pri" onClick={() => doReset(m.user_id)}>Save temporary password</button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {members === null && !message && <p className="mu">Loading…</p>}
      </Card>

      <Card>
        <h2>Add a person</h2>
        <form onSubmit={add} aria-label="Add a person">
          <div className="triple wide2">
            <div><label htmlFor="m-email">Email</label><input id="m-email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
            <div><label htmlFor="m-name">Name</label><input id="m-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
            <div><label htmlFor="m-role">Role</label>
              <select id="m-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
                {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
              </select></div>
          </div>
          <p className="mu small">{ROLE_HELP[form.role]}</p>
          <label htmlFor="m-pw">Temporary password (12+ characters)</label>
          <input id="m-pw" type="text" autoComplete="off" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} aria-describedby="m-pw-help" />
          <div id="m-pw-help" className="mu small">Needed for a new person. They must change it at first sign-in. If they already have an account in another organisation they keep their own password, and you can leave this blank.</div>
          <ErrorText id="m-err" text={formError} />
          <p><button className="btn pri" type="submit">Add person</button></p>
        </form>
      </Card>
    </>
  );
}
