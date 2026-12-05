import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, getMe, logout, switchOrg } from './api';
import ChangePassword from './ChangePassword';
import Login from './Login';
import Members, { ROLE_LABEL } from './Members';
import Wizard from './Wizard';
import type { Me } from './types';

type State = { status: 'loading' } | { status: 'out' } | { status: 'error'; message: string } | { status: 'in'; me: Me };
type Page = 'scenarios' | 'people' | 'password';
const COMING = ['Dashboard', 'Context & assets', 'Risk register', 'Control library', 'Evidence library', 'Agent workspace', 'Reports', 'Help & guides'];

export default function App() {
  const [state, setState] = useState<State>({ status: 'loading' });
  const [page, setPage] = useState<Page>('scenarios');
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    setState({ status: 'loading' });
    try { setState({ status: 'in', me: await getMe() }); }
    catch (e) { setState(e instanceof AuthError ? { status: 'out' } : { status: 'error', message: e instanceof ApiError ? e.message : 'Something went wrong.' }); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const signedOut = useCallback(() => { setPage('scenarios'); setState({ status: 'out' }); }, []);

  if (state.status === 'loading') return <div className="center"><p className="mu">Loading…</p></div>;
  if (state.status === 'error') return <div className="center"><div className="card narrow"><p role="alert" className="err block">{state.message}</p><button className="btn" onClick={load}>Try again</button></div></div>;
  if (state.status === 'out') return <Login onSignedIn={(me) => { setPage('scenarios'); setState({ status: 'in', me }); }} />;

  const me = state.me;
  if (me.must_change_password) return <div className="center"><ChangePassword forced onDone={load} /></div>;

  const role = me.org?.role ?? 'viewer';
  const isAdmin = role === 'admin';

  async function changeOrg(id: string) {
    try { setState({ status: 'in', me: await switchOrg(id) }); setPage('scenarios'); setNotice(''); }
    catch (e) { if (e instanceof AuthError) signedOut(); else setNotice(e instanceof ApiError ? e.message : 'Could not switch organisation.'); }
  }
  async function signOut() { try { await logout(); } catch { /* the session may already be gone */ } signedOut(); }

  return (
    <div className="app">
      <aside className="sb" aria-label="Main menu">
        <div className="logo">FAIR Studio</div>
        <div className="org">
          <small>Organisation</small>
          {me.orgs.length > 1 ? (
            <select aria-label="Organisation" value={me.org?.id ?? ''} onChange={(e) => changeOrg(e.target.value)}>
              {me.orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          ) : <b>{me.org?.name}</b>}
          <small>Your role: {ROLE_LABEL[role]}</small>
        </div>
        <button className={`nv${page === 'scenarios' ? ' on' : ''}`} onClick={() => setPage('scenarios')}>Scenarios</button>
        <button className={`nv${page === 'people' ? ' on' : ''}`} onClick={() => setPage('people')} disabled={!isAdmin} title={isAdmin ? '' : 'Admins only'}>Org &amp; users</button>
        {COMING.map((n) => <div key={n} className="nv" aria-disabled="true" title="Coming soon">{n}</div>)}
        <div className="spacer" />
        <div className="who">{me.user.name || me.user.email}</div>
        <button className="nv" onClick={() => setPage('password')}>Change password</button>
        <button className="nv" onClick={signOut}>Sign out</button>
      </aside>
      <main key={me.org?.id}>
        {notice && <div role="alert" className="err block">{notice}</div>}
        {page === 'scenarios' && <Wizard canRun={role === 'admin' || role === 'analyst'} roleLabel={ROLE_LABEL[role]} onSessionEnded={signedOut} />}
        {page === 'people' && isAdmin && <Members myUserId={me.user.id} onSessionEnded={signedOut} />}
        {page === 'password' && <ChangePassword forced={false} onDone={() => { setPage('scenarios'); setNotice(''); }} onCancel={() => setPage('scenarios')} />}
      </main>
    </div>
  );
}
