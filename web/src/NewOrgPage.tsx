import { FormEvent, useState } from 'react';
import { ApiError, AuthError, createOrganisation } from './api';
import { Card, ErrorText } from './components';

interface Props { onChanged: () => void; onSessionEnded: () => void }

/** Create a new organisation and its first admin. Only admins of the current organisation can open this page. */
export default function NewOrgPage({ onChanged, onSessionEnded }: Props) {
  const [name, setName] = useState('');
  const [adminName, setAdminName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(''); setMessage('');
    const orgName = name.trim();
    if (!orgName) { setError('Give the organisation a name.'); return; }
    const adminEmail = email.trim();
    if (!adminEmail) { setError('Enter the email address of the first admin.'); return; }
    setBusy(true);
    try {
      const out = await createOrganisation({
        name: orgName, admin_email: adminEmail, admin_name: adminName.trim(), initial_password: password || undefined,
      });
      const who = out.admin.name || out.admin.email;
      setMessage(out.new_user
        ? `The organisation "${out.name}" is created. ${who} is its first admin and must choose a new password at first sign-in.`
        : `The organisation "${out.name}" is created. ${who} is its first admin and signs in with the current password.`);
      setName(''); setAdminName(''); setEmail(''); setPassword('');
      onChanged();
    } catch (err) {
      if (err instanceof AuthError) { onSessionEnded(); return; }
      setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>New organisation</h1>
      <p className="mu">Create a separate organisation with its own people, projects and data. Each organisation keeps its own rows apart from every other organisation.</p>
      <Card>
        <h3>Organisation and first admin</h3>
        {message && <div role="status" className="note">{message}</div>}
        <form onSubmit={submit} aria-label="Create an organisation">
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
          <ErrorText id="org-err" text={error} />
          <p><button className="btn pri" type="submit" disabled={busy}>{busy ? 'Creating…' : 'Create organisation'}</button></p>
        </form>
      </Card>
    </>
  );
}
