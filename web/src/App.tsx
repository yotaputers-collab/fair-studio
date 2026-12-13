import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, getMe, logout, switchOrg } from './api';
import AgentWorkspace from './AgentWorkspace';
import AiProposalsPage from './AiProposalsPage';
import AiSettingsPage from './AiSettingsPage';
import ChangePassword from './ChangePassword';
import ContextAssetsPage from './ContextAssetsPage';
import EvidenceLibraryPage from './EvidenceLibraryPage';
import HelpPanel from './HelpPanel';
import Login from './Login';
import ControlLibrary from './ControlLibrary';
import Dashboard from './Dashboard';
import Members, { ROLE_LABEL } from './Members';
import ReportsPage from './ReportsPage';
import RiskProjectsPage from './RiskProjectsPage';
import RiskTrendsPage from './RiskTrendsPage';
import RiskRegister from './RiskRegister';
import Scenarios from './Scenarios';
import SettingsPage from './SettingsPage';
import SetupImportPage from './SetupImportPage';
import type { Me } from './types';

type State = { status: 'loading' } | { status: 'out' } | { status: 'error'; message: string } | { status: 'in'; me: Me };
type Page = 'dashboard' | 'scenarios' | 'context' | 'library' | 'register' | 'evidence' | 'agent' | 'reports' | 'projects' | 'trends' | 'help'
  | 'setup' | 'proposals' | 'settings' | 'ai' | 'people' | 'password';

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
          <b>{me.org?.name}</b>
          {me.orgs.length > 1 && (
            <>
              <small>Switch ({me.orgs.length} organisations)</small>
              <select aria-label={`Switch organisation (${me.orgs.length} organisations)`} value={me.org?.id ?? ''} onChange={(e) => changeOrg(e.target.value)}>
                {me.orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
              </select>
            </>
          )}
          <small>Your role: {ROLE_LABEL[role]}</small>
        </div>
        {/* Order follows the mock-ups: the everyday path first, admin tools lower down. */}
        <button className={`nv${page === 'dashboard' ? ' on' : ''}`} onClick={() => go('dashboard')}>Dashboard</button>
        <button className={`nv${page === 'context' ? ' on' : ''}`} onClick={() => go('context')}>Context &amp; assets</button>
        <button className={`nv${page === 'setup' ? ' on' : ''}`} onClick={() => go('setup')} disabled={!isAdmin} title={isAdmin ? '' : 'Admins only'}>Setup &amp; import</button>
        <button className={`nv${page === 'scenarios' ? ' on' : ''}`} onClick={() => go('scenarios')}>Scenarios</button>
        <button className={`nv${page === 'register' ? ' on' : ''}`} onClick={() => go('register')}>Risk register</button>
        <button className={`nv${page === 'library' ? ' on' : ''}`} onClick={() => go('library')}>Control library</button>
        <button className={`nv${page === 'evidence' ? ' on' : ''}`} onClick={() => go('evidence')}>Evidence library</button>
        <button className={`nv${page === 'agent' ? ' on' : ''}`} onClick={() => go('agent')}>Agent workspace</button>
        <button className={`nv${page === 'reports' ? ' on' : ''}`} onClick={() => go('reports')}>Reports</button>
        <button className={`nv${page === 'projects' ? ' on' : ''}`} onClick={() => go('projects')}>Risk projects</button>
        <button className={`nv${page === 'trends' ? ' on' : ''}`} onClick={() => go('trends')}>Risk trends</button>
        <button className={`nv${page === 'people' ? ' on' : ''}`} onClick={() => go('people')} disabled={!isAdmin} title={isAdmin ? '' : 'Admins only'}>Org &amp; users</button>
        <button className={`nv${page === 'help' ? ' on' : ''}`} onClick={() => go('help')}>Help &amp; guides</button>
        <div className="grp">Admin</div>
        <button className={`nv${page === 'settings' ? ' on' : ''}`} onClick={() => go('settings')} disabled={!isAdmin} title={isAdmin ? '' : 'Admins only'}>Settings</button>
        <button className={`nv${page === 'ai' ? ' on' : ''}`} onClick={() => go('ai')} disabled={!isAdmin} title={isAdmin ? '' : 'Admins only'}>AI settings</button>
        <button className={`nv${page === 'proposals' ? ' on' : ''}`} onClick={() => go('proposals')} disabled={!canEdit}
          title={canEdit ? '' : 'Analysts and admins only'}>AI proposals</button>
        <div className="spacer" />
        <div className="who">{me.user.name || me.user.email}</div>
        <button className="nv" onClick={() => go('password')}>Change password</button>
        <button className="nv" onClick={signOut}>Sign out</button>
      </aside>
      <main key={me.org?.id}>
        {notice && <div role="alert" className="err block">{notice}</div>}
        {page === 'dashboard' && <Dashboard canEdit={canEdit} onSessionEnded={signedOut} goLibrary={() => go('library')} goScenarios={() => go('scenarios')}
          onNew={() => { setTarget('new'); setPage('scenarios'); }}
          onOpen={(id) => { setTarget(id); setPage('scenarios'); }} />}
        {page === 'scenarios' && <Scenarios key={target ?? 'list'} initialOpen={target} canEdit={canEdit} roleLabel={ROLE_LABEL[role]} onSessionEnded={signedOut}
          goLibrary={() => go('library')} goProposals={() => go('proposals')} />}
        {page === 'context' && <ContextAssetsPage canEdit={canEdit} onSessionEnded={signedOut} />}
        {page === 'library' && <ControlLibrary canEdit={canEdit} onSessionEnded={signedOut} goProposals={() => go('proposals')} />}
        {page === 'register' && <RiskRegister canEdit={canEdit} role={role} onSessionEnded={signedOut}
          onOpen={(id) => { setTarget(id); setPage('scenarios'); }} />}
        {page === 'evidence' && <EvidenceLibraryPage onSessionEnded={signedOut} />}
        {page === 'agent' && <AgentWorkspace canEdit={canEdit} onSessionEnded={signedOut} goProposals={() => go('proposals')} />}
        {page === 'reports' && <ReportsPage onSessionEnded={signedOut} />}
        {page === 'projects' && <RiskProjectsPage canEdit={canEdit} onSessionEnded={signedOut} />}
        {page === 'trends' && <RiskTrendsPage onSessionEnded={signedOut} goProjects={() => go('projects')} />}
        {page === 'setup' && isAdmin && <SetupImportPage onSessionEnded={signedOut} goScenarios={() => go('scenarios')} />}
        {page === 'help' && <HelpPanel onClose={() => go('dashboard')} onAgent={() => go('agent')} onSetup={() => go(isAdmin ? 'setup' : 'context')} />}
        {page === 'proposals' && canEdit && <AiProposalsPage canEdit={canEdit} onSessionEnded={signedOut} />}
        {page === 'settings' && isAdmin && <SettingsPage onSessionEnded={signedOut} />}
        {page === 'ai' && isAdmin && <AiSettingsPage onSessionEnded={signedOut} />}
        {page === 'people' && isAdmin && <Members myUserId={me.user.id} onSessionEnded={signedOut} />}
        {page === 'password' && <ChangePassword forced={false} onDone={() => { go('dashboard'); setNotice(''); }} onCancel={() => go('dashboard')} />}
      </main>
    </div>
  );
}
