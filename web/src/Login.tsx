import { FormEvent, useState } from 'react';
import { ApiError, login } from './api';
import type { Me } from './types';

export default function Login({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim() || !password) { setError('Enter your email and password.'); return; }
    setBusy(true); setError('');
    try { onSignedIn(await login(email.trim(), password)); }
    catch (err) { setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.'); }
    finally { setBusy(false); }
  }

  return (
    <div className="center">
      <form className="card narrow" onSubmit={submit} aria-label="Sign in">
        <div className="logo dark">FAIR Studio</div>
        <h1>Sign in</h1>
        <label htmlFor="email">Email</label>
        <input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
        <label htmlFor="password">Password</label>
        <input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <div role="alert" className="err block">{error}</div>}
        <p><button className="btn pri" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button></p>
        <p className="mu small">Forgot your password? Ask an administrator of your organisation to reset it.</p>
      </form>
    </div>
  );
}
