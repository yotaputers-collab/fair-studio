import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import ControlLibrary from '../src/ControlLibrary';
import Dashboard from '../src/Dashboard';
import PlatformApp from '../src/PlatformApp';
import Scenarios from '../src/Scenarios';
import SettingsPage from '../src/SettingsPage';
import { control, detail, emptyDash, fullDash, member, mockApi, orgSettings, row } from './helpers';

const ended = vi.fn(), open = vi.fn(), goS = vi.fn(), goL = vi.fn(), newS = vi.fn();
beforeEach(() => { [ended, open, goS, goL, newS].forEach((f) => f.mockReset()); });
afterEach(() => vi.unstubAllGlobals());
const click = (name: string | RegExp) => userEvent.click(screen.getByRole('button', { name }));

// ---- dashboard -------------------------------------------------------------------------------------------------------
const dash = (canEdit = true) => render(<Dashboard projectId="" canEdit={canEdit} onOpen={open} goScenarios={goS} goLibrary={goL} onNew={newS} onSessionEnded={ended} />);

it('guides a new organisation to its first steps', async () => {
  mockApi({ 'GET /api/dashboard': { body: emptyDash() } });
  dash();
  expect(await screen.findByText('Nothing to show yet')).toBeInTheDocument();
  await click('Control library'); await click('Create a scenario');
  expect(goL).toHaveBeenCalled(); expect(goS).toHaveBeenCalled();
});

it('says when drafts are not counted and lets you include them', async () => {
  const api = mockApi({
    'GET /api/dashboard': { body: emptyDash({ include_drafts: false, excluded: 2 }) },
    'GET /api/dashboard?include_drafts=true': { body: fullDash() },
  });
  dash();
  expect(await screen.findByText('No approved scenarios yet')).toBeInTheDocument();
  expect(screen.getByText(/2 draft scenarios are not counted/)).toBeInTheDocument();
  await userEvent.click(screen.getByLabelText('Include draft scenarios'));
  expect(await screen.findByText('Exceeds appetite')).toBeInTheDocument();
  expect(api.count('GET /api/dashboard?include_drafts=true')).toBe(1);
});

it('shows the portfolio in plain language and opens a scenario from the table', async () => {
  mockApi({ 'GET /api/dashboard': { body: fullDash() } });
  dash();
  expect(await screen.findByText('₦318M', { selector: 'b' })).toBeInTheDocument();
  expect(screen.getByText('Exceeds appetite')).toBeInTheDocument();
  expect(screen.getByText('₦268M over')).toBeInTheDocument();
  expect(screen.getByText(/not the ₦568M you would get by adding each scenario/)).toBeInTheDocument();
  expect(screen.getByText('HIGH')).toBeInTheDocument(); expect(screen.getByText('LOW')).toBeInTheDocument();
  expect(screen.getByRole('img', { name: /Chance of losing more than/ })).toBeInTheDocument();
  expect(screen.getByText(/10,000 simulated years each, triangular/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: /SCN-02/ }));
  expect(open).toHaveBeenCalledWith('s2');
});

it('says "within appetite" when it is', async () => {
  const f = fullDash();
  f.portfolio = { ...f.portfolio!, appetite_status: 'within', appetite_remaining: 20e6 };
  mockApi({ 'GET /api/dashboard': { body: f } });
  dash();
  expect(await screen.findByText('Within appetite')).toBeInTheDocument(); expect(screen.getByText('₦20.0M to spare')).toBeInTheDocument();
});

it('returns to sign-in if the session has ended', async () => {
  mockApi({ 'GET /api/dashboard': { status: 401, body: {} } });
  dash();
  await vi.waitFor(() => expect(ended).toHaveBeenCalled());
});

// ---- scenario list ---------------------------------------------------------------------------------------------------
const list = (canEdit = true) => render(<Scenarios projectId="" canEdit={canEdit} roleLabel="Viewer" onSessionEnded={ended} goLibrary={goL} />);

it('lists scenarios with their last result and flags stale ones', async () => {
  mockApi({ 'GET /api/scenarios': { body: [row(), row({ id: 's2', code: 'SCN-02', name: 'Ransomware', last_run: null }),
    row({ id: 's3', code: 'SCN-03', name: 'Breach', last_run: { at: '2026-12-02T10:00:00Z', version: 1, residual: 211e6, inherent: 7.9e9, stale: true } })] } });
  list();
  expect(await screen.findByText('₦316M')).toBeInTheDocument();
  expect(screen.getByText('Not run yet')).toBeInTheDocument();
  expect(screen.getByText(/Out of date: changed since this run/)).toBeInTheDocument();
});

it('duplicates and archives, and can show archived scenarios', async () => {
  let archived = false;
  const api = mockApi({
    'GET /api/scenarios': () => ({ body: [row({ archived })] }),
    'GET /api/scenarios?include_archived=true': { body: [row({ archived: true })] },
    'POST /api/scenarios/s1/duplicate': { status: 201, body: detail({ id: 's9' }) },
    'PATCH /api/scenarios/s1': (b) => { archived = b.archived; return { body: detail({ archived }) }; },
  });
  list();
  await screen.findByText('Phishing attack');
  await click('Duplicate SCN-01'); expect(await screen.findByText('Copied SCN-01.')).toBeInTheDocument();
  await click('Archive SCN-01'); expect(await screen.findByText('Archived SCN-01.')).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'PATCH /api/scenarios/s1')!.body).toEqual({ archived: true });
  await userEvent.click(screen.getByLabelText('Show archived'));
  expect(await screen.findByText('Archived', { selector: '.pill' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Restore SCN-01' })).toBeInTheDocument();
});

it('gives viewers a list without the buttons that change things', async () => {
  mockApi({ 'GET /api/scenarios': { body: [row()] } });
  list(false);
  await screen.findByText('Phishing attack');
  expect(screen.queryByRole('button', { name: '+ New scenario' })).toBeNull();
  expect(screen.queryByRole('button', { name: /Duplicate/ })).toBeNull(); expect(screen.queryByRole('button', { name: /Archive/ })).toBeNull();
  expect(screen.getByRole('button', { name: 'Open SCN-01' })).toHaveTextContent('View');
});

it('explains an empty list', async () => {
  mockApi({ 'GET /api/scenarios': { body: [] } });
  list();
  expect(await screen.findByText(/No scenarios yet/)).toBeInTheDocument();
});

// ---- control library -------------------------------------------------------------------------------------------------
const lib = (canEdit = true) => render(<ControlLibrary projectId="" canEdit={canEdit} onSessionEnded={ended} />);

it('changes a status for everyone and says how many scenarios are affected', async () => {
  const api = mockApi({
    'GET /api/controls': { body: [control({ used_in: 3 })] },
    'PATCH /api/controls/c1': (b) => ({ body: control({ ...b, used_in: 3 }) }),
  });
  lib();
  await screen.findByText('MFA for all users');
  await userEvent.selectOptions(screen.getByLabelText('Status of CTRL-003'), 'implemented');
  expect(await screen.findByText(/CTRL-003 is now “Implemented”. This changes the results of 3 scenarios/)).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'PATCH /api/controls/c1')!.body).toEqual({ status: 'implemented' });
});

it('adds a control: checks the form first, then sends percentages as fractions', async () => {
  const api = mockApi({ 'GET /api/controls': { body: [] }, 'POST /api/controls': (b) => ({ status: 201, body: control({ ...b }) }) });
  lib();
  await screen.findByText(/No controls yet/);
  await click('+ Add control'); await click('Save control');
  expect(screen.getByText('Give the control a code, for example CTRL-003')).toBeInTheDocument();
  expect(api.count('POST /api/controls')).toBe(0);
  await userEvent.type(screen.getByLabelText('Code'), 'CTRL-020'); await userEvent.type(screen.getByLabelText('Name'), 'Full-disk encryption');
  await userEvent.type(screen.getByLabelText('Smaller loss %'), '40'); await userEvent.type(screen.getByLabelText('Cost ₦ (optional)'), '5m');
  await userEvent.type(screen.getByLabelText('Fewer successes %'), '150'); await click('Save control');
  expect(screen.getByText('Enter 0 to 100')).toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText('Fewer successes %')); await userEvent.type(screen.getByLabelText('Fewer successes %'), '20');
  await click('Save control');
  await vi.waitFor(() => expect(api.count('POST /api/controls')).toBe(1));
  expect(api.calls.find((c) => c.key === 'POST /api/controls')!.body).toMatchObject({ code: 'CTRL-020', name: 'Full-disk encryption', vuln_red: 0.2, lm_red: 0.4, tef_red: 0, cost: 5e6, coverage: null, status: 'not_implemented' });
});

it('shows the server reason when a control cannot be archived, and shows a duplicate code', async () => {
  mockApi({
    'GET /api/controls': { body: [control({ used_in: 1 })] },
    'PATCH /api/controls/c1': (b) => (b.archived ? { status: 409, body: { detail: 'This control is used in 1 scenario(s). Remove it from them, or set its status to Not implemented.' } } : { status: 409, body: { detail: 'A control with code CTRL-009 already exists' } }),
  });
  lib();
  await screen.findByText('MFA for all users');
  await click('Archive CTRL-003');
  expect(await screen.findByText(/used in 1 scenario/)).toBeInTheDocument();
  await click('Edit CTRL-003'); await userEvent.clear(screen.getByLabelText('Code')); await userEvent.type(screen.getByLabelText('Code'), 'CTRL-009'); await click('Save control');
  expect(await screen.findByText('A control with code CTRL-009 already exists')).toBeInTheDocument();
});

it('is read-only for viewers', async () => {
  mockApi({ 'GET /api/controls': { body: [control()] } });
  lib(false);
  await screen.findByText('MFA for all users');
  expect(screen.queryByRole('button', { name: '+ Add control' })).toBeNull(); expect(screen.queryByLabelText('Status of CTRL-003')).toBeNull();
  expect(screen.getByText('Not implemented')).toBeInTheDocument();
});

// ---- platform owner: organisation manager (outside every organisation) ------------------------------------------------
const platformUser = { user: { id: 'p1', email: 'owner@example.test', name: 'Owner' } };
const platformOrg = (over: Record<string, unknown> = {}) => ({ id: 'o1', name: 'Existing Bank', created_at: '2026-12-01T00:00:00Z', people: 2, projects: 1, ...over });

it('signs a platform owner in and creates an organisation with its first admin', async () => {
  let signedIn = false;
  const api = mockApi({
    'GET /api/platform/auth/me': () => (signedIn ? { body: platformUser } : { status: 401, body: { detail: 'not signed in' } }),
    'POST /api/platform/auth/login': (b) => (b.password === 'Right-Password-1'
      ? (signedIn = true, { body: platformUser }) : { status: 401, body: { detail: 'Email or password is incorrect' } }),
    'GET /api/platform/orgs': { body: [platformOrg()] },
    'POST /api/platform/orgs': (b) => (b.name === 'Existing Bank'
      ? { status: 409, body: { detail: 'An organisation with this name already exists' } }
      : { status: 201, body: { org_id: 'o9', name: b.name, new_user: true,
          admin: member({ user_id: 'u9', email: b.admin_email, name: b.admin_name, role: 'admin', must_change_password: true }) } }),
  });
  render(<PlatformApp />);
  expect(await screen.findByRole('heading', { name: 'Organisation manager' })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText('Email'), 'owner@example.test');
  await userEvent.type(screen.getByLabelText('Password'), 'wrong');
  await click('Sign in');
  expect(await screen.findByText('Email or password is incorrect')).toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText('Password')); await userEvent.type(screen.getByLabelText('Password'), 'Right-Password-1');
  await click('Sign in');
  expect(await screen.findByRole('heading', { name: 'Organisations' })).toBeInTheDocument();
  expect(await screen.findByText('Existing Bank')).toBeInTheDocument();
  await click('Create organisation');
  expect(screen.getByText('Give the organisation a name.')).toBeInTheDocument();
  expect(api.count('POST /api/platform/orgs')).toBe(0);
  await userEvent.type(screen.getByLabelText('Organisation name'), 'Existing Bank');
  await userEvent.type(screen.getByLabelText('Admin email'), 'new@example.test');
  await userEvent.type(screen.getByLabelText(/Temporary password/), 'Temporary-Pass-7391');
  await click('Create organisation');
  expect(await screen.findByText('An organisation with this name already exists')).toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText('Organisation name')); await userEvent.type(screen.getByLabelText('Organisation name'), 'New Bank');
  await userEvent.type(screen.getByLabelText('Admin name'), 'Ngozi');
  await click('Create organisation');
  expect(await screen.findByText(/The organisation "New Bank" is created/)).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'POST /api/platform/orgs')!.body).toEqual({ name: 'Existing Bank', admin_email: 'new@example.test', admin_name: '', initial_password: 'Temporary-Pass-7391' });
  expect(screen.getByLabelText('Organisation name')).toHaveValue('');
});

it('deletes an organisation only after the name is typed', async () => {
  const api = mockApi({
    'GET /api/platform/auth/me': { body: platformUser },
    'GET /api/platform/orgs': { body: [platformOrg()] },
    'DELETE /api/platform/orgs/o1': { body: { status: 'organisation deleted' } },
  });
  render(<PlatformApp />);
  await userEvent.click(await screen.findByRole('button', { name: 'Delete Existing Bank' }));
  const form = screen.getByRole('form', { name: 'Confirm delete Existing Bank' });
  const box = form.querySelector('input')!;
  await userEvent.type(box, 'wrong');
  await userEvent.click(screen.getByRole('button', { name: 'Delete organisation' }));
  expect(screen.getByText('Type the organisation name exactly to confirm.')).toBeInTheDocument();
  expect(api.count('DELETE /api/platform/orgs/o1')).toBe(0);
  await userEvent.clear(box); await userEvent.type(box, 'Existing Bank');
  await userEvent.click(screen.getByRole('button', { name: 'Delete organisation' }));
  expect(await screen.findByText(/and all its data are deleted/)).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'DELETE /api/platform/orgs/o1')!.body).toEqual({ confirm_name: 'Existing Bank' });
});

// ---- settings --------------------------------------------------------------------------------------------------------
it('shows settings the way people type them, checks them, and saves', async () => {
  const api = mockApi({ 'GET /api/orgs/current/settings': { body: orgSettings }, 'PUT /api/orgs/current/settings': (b) => ({ body: b }) });
  render(<SettingsPage onSessionEnded={ended} />);
  expect(await screen.findByLabelText('Annual risk appetite (₦)')).toHaveValue('50m');
  expect(screen.getByLabelText('Critical above (₦)')).toHaveValue('400m');
  expect(screen.getByLabelText(/Share counted when a control is partly implemented/)).toHaveValue('50');
  const crit = screen.getByLabelText('Critical above (₦)');
  await userEvent.clear(crit); await userEvent.type(crit, '100m'); await click('Save settings');
  expect(screen.getByText('Levels must rise: Medium, then High, then Critical')).toBeInTheDocument();
  expect(api.count('PUT /api/orgs/current/settings')).toBe(0);
  await userEvent.clear(crit); await userEvent.type(crit, '500m');
  await userEvent.clear(screen.getByLabelText('Annual risk appetite (₦)')); await userEvent.type(screen.getByLabelText('Annual risk appetite (₦)'), '80m');
  await userEvent.selectOptions(screen.getByLabelText('How the three numbers are used'), 'pert');
  await userEvent.click(screen.getByLabelText(/Count draft scenarios/));
  await click('Save settings');
  expect(await screen.findByText(/Settings saved/)).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'PUT /api/orgs/current/settings')!.body).toMatchObject({
    appetite_annual: 80e6, level_critical: 500e6, level_high: 200e6, level_medium: 50e6, distribution: 'pert', include_drafts: false, partial_coverage: 0.5, iterations: 10000 });
});
