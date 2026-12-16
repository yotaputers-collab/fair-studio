import { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  ApiError, AuthError, createOrganisation, deleteOrganisation, listOrganisations,
  platformLogin, platformLogout, platformMe,
} from './api';
import type { PlatformOrg, PlatformUser } from './api';
import { Card, ErrorText } from './components';

const message = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');

/**
 * Organisation manager. A platform owner signs in here, outside every organisation.
 * It creates organisations with their first admin, and deletes an organisation and all its data.
 */
export default function PlatformApp() {
  const [phase, setPhase] = useState<'loading' | 'out' | 'in'>('loading');
  const [user, setUser] = useState<PlatformUser | null>(null);
  const [startError, setStartError] = useState('');

  const check = useCallback(async () => {
    setPhase('loading'); setStartError('');
    try {
      const me = await platformMe();
      setUser(me.user); setPhase('in');
    } catch (e) {
      setUser(null); setPhase('out');
      if (!(e instanceof AuthError)) setStartError(message(e));
    }
  }, []);
  useEffect(() => { void check(); }, [check]);

  if (phase === 'loading') return <div className="center"><p className="mu">Loading…</p></div>;
  if (phase === 'out' || !user) {
    return <PlatformSignIn startError={startError} onSignedIn={(u) => { setUser(u); setPhase('in'); }} />;
  }
  return <OrgManager user={user} onSignedOut={() => { setUser(null); setPhase('out'); }} />;
}

function PlatformSignIn({ startError, onSignedIn }: { startError: string; onSignedIn: (u: PlatformUser) => void }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (!email.trim() || !password) { setError('Enter your email and password.'); return; }
    setBusy(true); setError('');
    try { onSignedIn((await platformLogin(email.trim(), password)).user); }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }

  return (
    <div className="center">
      <form className="card narrow" onSubmit={submit} aria-label="Platform owner sign in">
        <div className="logo dark">FAIR Studio</div>
        <h1>Organisation manager</h1>
        <p className="mu">This page is for the platform owner. It sits outside every organisation.</p>
        {startError && <div role="alert" className="err block">{startError}</div>}
        <label htmlFor="platform-email">Email</label>
        <input id="platform-email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
        <label htmlFor="platform-password">Password</label>
        <input id="platform-password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <div role="alert" className="err block">{error}</div>}
        <p><button className="btn pri" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button></p>
      </form>
    </div>
  );
}

function OrgManager({ user, onSignedOut }: { user: PlatformUser; onSignedOut: () => void }) {
  const [orgs, setOrgs] = useState<PlatformOrg[] | null>(null);
  const [loadError, setLoadError] = useState('');
  const [notice, setNotice] = useState('');
  const [name, setName] = useState('');
  const [adminName, setAdminName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [createError, setCreateError] = useState('');
  const [busy, setBusy] = useState(false);
  const [deleteId, setDeleteId] = useState('');
  const [confirmName, setConfirmName] = useState('');
  const [deleteError, setDeleteError] = useState('');

  const load = useCallback(async () => {
    try { setOrgs(await listOrganisations()); setLoadError(''); }
    catch (e) { if (e instanceof AuthError) { onSignedOut(); return; } setLoadError(message(e)); }
  }, [onSignedOut]);
  useEffect(() => { void load(); }, [load]);

  async function signOut() {
    try { await platformLogout(); } catch { /* the session may already be gone */ }
    onSignedOut();
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setCreateError(''); setNotice('');
    const orgName = name.trim();
    if (!orgName) { setCreateError('Give the organisation a name.'); return; }
    const adminEmail = email.trim();
    if (!adminEmail) { setCreateError('Enter the email address of the first admin.'); return; }
    setBusy(true);
    try {
      const out = await createOrganisation({
        name: orgName, admin_email: adminEmail, admin_name: adminName.trim(), initial_password: password || undefined,
      });
      const who = out.admin.name || out.admin.email;
      setNotice(out.new_user
        ? `The organisation "${out.name}" is created. ${who} is its first admin and must choose a new password at first sign-in.`
        : `The organisation "${out.name}" is created. ${who} is its first admin and signs in with the current password.`);
      setName(''); setAdminName(''); setEmail(''); setPassword('');
      await load();
    } catch (err) {
      if (err instanceof AuthError) { onSignedOut(); return; }
      setCreateError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove(org: PlatformOrg) {
    if (busy) return;
    setDeleteError(''); setNotice('');
    if (confirmName.trim() !== org.name) { setDeleteError('Type the organisation name exactly to confirm.'); return; }
    setBusy(true);
    try {
      await deleteOrganisation(org.id, confirmName.trim());
      setNotice(`The organisation "${org.name}" and all its data are deleted.`);
      setDeleteId(''); setConfirmName('');
      await load();
    } catch (err) {
      if (err instanceof AuthError) { onSignedOut(); return; }
      setDeleteError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <h1>Organisations</h1>
      <p className="row wrap">
        <span className="mu">Signed in as <b>{user.name || user.email}</b> ({user.email}).</span>
        <button className="btn" onClick={signOut}>Sign out</button>
      </p>
      {notice && <div role="status" className="note">{notice}</div>}
      {loadError && <div role="alert" className="err block">{loadError}</div>}

      <Card>
        <h3>All organisations</h3>
        {orgs === null ? <p className="mu">Loading…</p> : orgs.length === 0 ? <p className="mu">No organisations yet.</p> : (
          <table>
            <thead><tr><th>Name</th><th>Active people</th><th>Projects</th><th /></tr></thead>
            <tbody>
              {orgs.map((o) => (
                <tr key={o.id}>
                  <td>{o.name}</td>
                  <td>{o.people}</td>
                  <td>{o.projects}</td>
                  <td>
                    <button className="btn" aria-label={`Delete ${o.name}`} onClick={() => { setDeleteId(o.id); setConfirmName(''); setDeleteError(''); }}>Delete</button>
                    {deleteId === o.id && (
                      <div className="approval" role="form" aria-label={`Confirm delete ${o.name}`}>
                        <p className="mu">This removes the organisation and all its projects, scenarios, controls and people. This cannot be undone.</p>
                        <label htmlFor={`confirm-${o.id}`}>Type the organisation name to confirm</label>
                        <input id={`confirm-${o.id}`} value={confirmName} onChange={(e) => setConfirmName(e.target.value)} />
                        <ErrorText id={`del-err-${o.id}`} text={deleteError} />
                        <p className="row">
                          <button className="btn" disabled={busy} onClick={() => void remove(o)}>{busy ? 'Deleting…' : 'Delete organisation'}</button>
                          <button className="btn" onClick={() => { setDeleteId(''); setConfirmName(''); setDeleteError(''); }}>Cancel</button>
                        </p>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Card>
        <h3>New organisation</h3>
        <p className="mu">Create a separate organisation with its own people, projects and data.</p>
        <form onSubmit={create} aria-label="Create an organisation">
          <div>
            <label htmlFor="org-name">Organisation name</label>
            <input id="org-name" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="e.g. My Bank" />
          </div>
          <div className="triple wide2">
            <div>
              <label htmlFor="org-admin-name">Admin name</label>
              <input id="org-admin-name" value={adminName} maxLength={200} onChange={(e) => setAdminName(e.target.value)} placeholder="e.g. Ada Obi" />
            </div>
            <div>
              <label htmlFor="org-admin-email">Admin email</label>
              <input id="org-admin-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="e.g. ada@example.com" />
            </div>
          </div>
          <label htmlFor="org-admin-pw">Temporary password (12+ characters)</label>
          <input id="org-admin-pw" type="text" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} aria-describedby="org-admin-pw-help" />
          <div id="org-admin-pw-help" className="mu small">Needed when the admin email has no account yet. That person must choose a new password at first sign-in. If the person already has an account in another organisation, leave this blank and they keep their own password.</div>
          <ErrorText id="org-err" text={createError} />
          <p><button className="btn pri" type="submit" disabled={busy}>{busy ? 'Creating…' : 'Create organisation'}</button></p>
        </form>
      </Card>
    </main>
  );
}
