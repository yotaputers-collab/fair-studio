import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, getMe, logout, switchOrg } from './api';
import AgentWorkspace from './AgentWorkspace';
import AiProposalsPage from './AiProposalsPage';
import AiSettingsPage from './AiSettingsPage';
import ChangePassword from './ChangePassword';
import ContextAssetsPage from './ContextAssetsPage';
import EvidenceLibraryPage from './EvidenceLibraryPage';
import Login from './Login';
import ControlLibrary from './ControlLibrary';
import Dashboard from './Dashboard';
import Members, { ROLE_LABEL } from './Members';
import RiskRegister from './RiskRegister';
import Scenarios from './Scenarios';
import SettingsPage from './SettingsPage';
import type { Me } from './types';

type State = { status: 'loading' } | { status: 'out' } | { status: 'error'; message: string } | { status: 'in'; me: Me };
type Page = 'dashboard' | 'scenarios' | 'context' | 'library' | 'register' | 'evidence' | 'agent' | 'proposals' | 'settings' | 'ai' | 'people' | 'password';
const COMING = ['Reports', 'Help & guides'];

export default function App() {
  const [state, setState] = useState<State>({ status: 'loading' });
  const [page, setPage] = useState<Page>('dashboard');
  const [target, setTarget] = useState<string | null>(null);
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    setState({ status: 'loading' });
    try { setState({ status: 'in', me: await getMe() }); }
    catch (e) { setState(e instanceof AuthError ? { status: 'out' } : { status: 'error', message: e instanceof ApiError ? e.message : 'Something went wrong.' }); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const signedOut = useCallback(() => { setPage('dashboard'); setState({ status: 'out' }); }, []);

  if (state.status === 'loading') return <div className="center"><p className="mu">Loading…</p></div>;
  if (state.status === 'error') return <div className="center"><div className="card narrow"><p role="alert" className="err block">{state.message}</p><button className="btn" onClick={load}>Try again</button></div></div>;
  if (state.status === 'out') return <Login onSignedIn={(me) => { setPage('dashboard'); setState({ status: 'in', me }); }} />;

  const me = state.me;
  if (me.must_change_password) return <div className="center"><ChangePassword forced onDone={load} /></div>;

  const role = me.org?.role ?? 'viewer';
  const isAdmin = role === 'admin';
  const canEdit = role === 'admin' || role === 'analyst';
  const go = (p: Page) => { setTarget(null); setPage(p); };

  async function changeOrg(id: string) {
    try { setState({ status: 'in', me: await switchOrg(id) }); go('dashboard'); setNotice(''); }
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
        <button className={`nv${page === 'dashboard' ? ' on' : ''}`} onClick={() => go('dashboard')}>Dashboard</button>
        <button className={`nv${page === 'scenarios' ? ' on' : ''}`} onClick={() => go('scenarios')}>Scenarios</button>
        <button className={`nv${page === 'context' ? ' on' : ''}`} onClick={() => go('context')}>Context &amp; assets</button>
        <button className={`nv${page === 'library' ? ' on' : ''}`} onClick={() => go('library')}>Control library</button>
        <button className={`nv${page === 'register' ? ' on' : ''}`} onClick={() => go('register')}>Risk register</button>
        <button className={`nv${page === 'evidence' ? ' on' : ''}`} onClick={() => go('evidence')}>Evidence library</button>
        <button className={`nv${page === 'agent' ? ' on' : ''}`} onClick={() => go('agent')}>Agent workspace</button>
        <button className={`nv${page === 'proposals' ? ' on' : ''}`} onClick={() => go('proposals')} disabled={!canEdit}
          title={canEdit ? '' : 'Analysts and admins only'}>AI proposals</button>
        <button className={`nv${page === 'settings' ? ' on' : ''}`} onClick={() => go('settings')} disabled={!isAdmin} title={isAdmin ? '' : 'Admins only'}>Settings</button>
        <button className={`nv${page === 'ai' ? ' on' : ''}`} onClick={() => go('ai')} disabled={!isAdmin} title={isAdmin ? '' : 'Admins only'}>AI settings</button>
        <button className={`nv${page === 'people' ? ' on' : ''}`} onClick={() => go('people')} disabled={!isAdmin} title={isAdmin ? '' : 'Admins only'}>Org &amp; users</button>
        {COMING.map((n) => <div key={n} className="nv" aria-disabled="true" title="Coming soon">{n}</div>)}
        <div className="spacer" />
        <div className="who">{me.user.name || me.user.email}</div>
        <button className="nv" onClick={() => go('password')}>Change password</button>
        <button className="nv" onClick={signOut}>Sign out</button>
      </aside>
      <main key={me.org?.id}>
        {notice && <div role="alert" className="err block">{notice}</div>}
        {page === 'dashboard' && <Dashboard canEdit={canEdit} onSessionEnded={signedOut} goLibrary={() => go('library')} goScenarios={() => go('scenarios')}
          onOpen={(id) => { setTarget(id); setPage('scenarios'); }} />}
        {page === 'scenarios' && <Scenarios key={target ?? 'list'} initialOpen={target} canEdit={canEdit} roleLabel={ROLE_LABEL[role]} onSessionEnded={signedOut}
          goLibrary={() => go('library')} goProposals={() => go('proposals')} />}
        {page === 'context' && <ContextAssetsPage canEdit={canEdit} onSessionEnded={signedOut} />}
        {page === 'library' && <ControlLibrary canEdit={canEdit} onSessionEnded={signedOut} goProposals={() => go('proposals')} />}
        {page === 'register' && <RiskRegister canEdit={canEdit} role={role} onSessionEnded={signedOut}
          onOpen={(id) => { setTarget(id); setPage('scenarios'); }} />}
        {page === 'evidence' && <EvidenceLibraryPage onSessionEnded={signedOut} />}
        {page === 'agent' && <AgentWorkspace canEdit={canEdit} onSessionEnded={signedOut} goProposals={() => go('proposals')} />}
        {page === 'proposals' && canEdit && <AiProposalsPage canEdit={canEdit} onSessionEnded={signedOut} />}
        {page === 'settings' && isAdmin && <SettingsPage onSessionEnded={signedOut} />}
        {page === 'ai' && isAdmin && <AiSettingsPage onSessionEnded={signedOut} />}
        {page === 'people' && isAdmin && <Members myUserId={me.user.id} onSessionEnded={signedOut} />}
        {page === 'password' && <ChangePassword forced={false} onDone={() => { go('dashboard'); setNotice(''); }} onCancel={() => go('dashboard')} />}
      </main>
    </div>
  );
}
