import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import ScenarioEditor from '../src/ScenarioEditor';
import { control, detail, mockApi, orgSettings, runRow, savedRun } from './helpers';

const onBack = vi.fn(), ended = vi.fn(), goLib = vi.fn();
beforeEach(() => { onBack.mockReset(); ended.mockReset(); goLib.mockReset(); });
afterEach(() => vi.unstubAllGlobals());
const editor = (props: { id?: string | null; canEdit?: boolean } = {}) =>
  render(<ScenarioEditor projectId="" scenarioId={props.id ?? null} canEdit={props.canEdit ?? true} roleLabel="Viewer" onBack={onBack} onSessionEnded={ended} goLibrary={goLib} />);
const click = (name: string | RegExp) => userEvent.click(screen.getByRole('button', { name }));
const base = { 'GET /api/orgs/current/settings': { body: orgSettings } };

it('builds the example, saves it, runs it and shows plain-language results', async () => {
  const api = mockApi({
    ...base,
    'GET /api/controls': { body: [] },
    'POST /api/controls': (b) => ({ status: 201, body: control({ ...b, id: `id-${b.code}` }) }),
    'POST /api/scenarios': { status: 201, body: detail({ controls: [] }) },
    'POST /api/scenarios/s1/run': { body: savedRun() },
    'GET /api/scenarios/s1/runs': { body: [runRow()] },
  });
  editor();
  await screen.findByRole('button', { name: /Load example/ });
  await click(/Load example/);
  await vi.waitFor(() => expect(api.count('POST /api/controls')).toBe(5));
  expect(api.calls.filter((c) => c.key === 'POST /api/controls').map((c) => c.body.code)).toContain('CTRL-003');
  await click('Next'); await click('Next');
  expect(screen.getByText(/Today: fewer attempts 32\.5%, fewer successes 40%, smaller loss 40%/)).toBeInTheDocument();
  await click('Next');
  await click('Run simulation');
  expect(await screen.findByText(/On average you can expect to lose about ₦316M a year/)).toBeInTheDocument();
  const save = api.calls.find((c) => c.key === 'POST /api/scenarios')!.body;
  expect(save).toMatchObject({ name: 'Phishing attack: staff credential theft', vuln: [0.12, 0.31, 0.58], primary: [30e6, 80e6, 250e6], secondary: [7.5e6, 12e6, 34e6] });
  expect(save.controls).toHaveLength(5);
  expect(save.controls.every((c: { tef_red: null }) => c.tef_red === null)).toBe(true);        // nothing overridden: library values are used
  expect(api.calls.find((c) => c.key === 'POST /api/scenarios/s1/run')!.body).toEqual({ n: 10000, dist: 'triangular', appetite: 5e7 });
  expect(screen.getByText('Earlier runs')).toBeInTheDocument();
  expect(screen.getByText(/seed 42/)).toBeInTheDocument();
});

it('reuses controls already in the library instead of creating duplicates', async () => {
  const api = mockApi({
    ...base,
    'GET /api/controls': { body: [control({ id: 'c3', code: 'CTRL-003', vuln_red: 0.6 })] },
    'POST /api/controls': (b) => ({ status: 201, body: control({ ...b, id: `id-${b.code}` }) }),
  });
  editor();
  await screen.findByRole('button', { name: /Load example/ });
  await click(/Load example/);
  await vi.waitFor(() => expect(api.count('POST /api/controls')).toBe(4));
  expect(api.calls.filter((c) => c.key === 'POST /api/controls').map((c) => c.body.code)).not.toContain('CTRL-003');
});

it('opens a saved scenario, tracks unsaved changes and saves a new version', async () => {
  const api = mockApi({
    ...base,
    'GET /api/controls': { body: [control(), control({ id: 'c2', code: 'CTRL-004', name: 'Training', status: 'implemented' })] },
    'GET /api/scenarios/s1': { body: detail() }, 'GET /api/scenarios/s1/runs': { body: [] },
    'PUT /api/scenarios/s1': (b) => ({ body: detail({ name: b.name, version: 2, current_version: 2 }) }),
  });
  editor({ id: 's1' });
  expect(await screen.findByDisplayValue('Phishing attack')).toBeInTheDocument();
  expect(screen.getByText(/All changes saved/)).toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText('Name')); await userEvent.type(screen.getByLabelText('Name'), 'Phishing attack v2');
  expect(screen.getByText(/Unsaved changes/)).toBeInTheDocument();
  await click('Next');                                                              // the Estimate step shows values the way people type them
  expect(screen.getByLabelText('Minimum', { selector: '#primary-0' })).toHaveValue('30m');
  expect(screen.getByLabelText('Most likely', { selector: '#secondary-1' })).toHaveValue('12m');
  expect(screen.getByLabelText('Maximum', { selector: '#vuln-2' })).toHaveValue('58');
  await click('Save');
  expect(await screen.findByText(/Saved as SCN-01, version 2/)).toBeInTheDocument();
  expect(api.calls.find((c) => c.key === 'PUT /api/scenarios/s1')!.body).toMatchObject({ version: 1, name: 'Phishing attack v2' });
  expect(screen.getByText(/All changes saved/)).toBeInTheDocument();
});

it('lets you choose library controls and override one effect for this scenario only', async () => {
  const api = mockApi({
    ...base,
    'GET /api/controls': { body: [control(), control({ id: 'c2', code: 'CTRL-004', name: 'Training', status: 'implemented', tef_red: 0.25, vuln_red: 0.25 })] },
    'GET /api/scenarios/s1': { body: detail({ controls: [] }) }, 'GET /api/scenarios/s1/runs': { body: [] },
    'GET /api/scenarios/s1/control-effects': { body: [] },
    'GET /api/orgs/current/context': { body: { sector: '', size_band: '', countries: '', regulations: '', crown_jewels: '', notes: '', updated_at: null, updated_by: '' } },
    'PUT /api/scenarios/s1': () => ({ body: detail({ version: 2, controls: [] }) }),
  });
  editor({ id: 's1' });
  await screen.findByDisplayValue('Phishing attack');
  await click('Next'); await click('Next');
  await screen.findByText('No controls linked yet.');
  await userEvent.selectOptions(screen.getByLabelText('Add a control from your library'), 'c1');
  const vuln = screen.getByLabelText('Fewer successes for CTRL-003, in percent');
  expect(vuln).toHaveAttribute('placeholder', '70');
  await userEvent.type(vuln, '50');
  await click('Save');
  await vi.waitFor(() => expect(api.count('PUT /api/scenarios/s1')).toBe(1));
  expect(api.calls.find((c) => c.key === 'PUT /api/scenarios/s1')!.body.controls).toEqual([{ control_id: 'c1', tef_red: null, vuln_red: 0.5, lm_red: null, note: '' }]);
});

it('stops on a bad value and explains it; a flat range only warns', async () => {
  mockApi({ ...base, 'GET /api/controls': { body: [] }, 'GET /api/scenarios/s1': { body: detail({ secondary: [0, 0, 0] }) }, 'GET /api/scenarios/s1/runs': { body: [] } });
  editor({ id: 's1' });
  await screen.findByDisplayValue('Phishing attack'); await click('Next');
  expect(screen.getByText(/Knock-on loss each time: minimum and maximum are equal/)).toBeInTheDocument();
  const f = screen.getByLabelText('Maximum', { selector: '#vuln-2' });
  await userEvent.clear(f); await userEvent.type(f, '150');
  await click('Next');
  expect(screen.getByText('A chance cannot be above 100%')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'How big, how often?' })).toBeInTheDocument();
});

it('shows the server message when someone else saved first, and ends the session on 401', async () => {
  let status = 409;
  mockApi({
    ...base, 'GET /api/controls': { body: [] }, 'GET /api/scenarios/s1': { body: detail({ controls: [] }) }, 'GET /api/scenarios/s1/runs': { body: [] },
    'PUT /api/scenarios/s1': () => (status === 409 ? { status, body: { detail: 'Someone else changed this scenario since you opened it. Reload it to see their changes.' } } : { status, body: { detail: 'not signed in' } }),
  });
  editor({ id: 's1' });
  await screen.findByDisplayValue('Phishing attack');
  await userEvent.type(screen.getByLabelText('Description (optional)'), 'x');
  await click('Save');
  expect(await screen.findByText(/Someone else changed this scenario/)).toBeInTheDocument();
  status = 401; await click('Save');
  await vi.waitFor(() => expect(ended).toHaveBeenCalledTimes(1));
});

it('asks before leaving with unsaved changes', async () => {
  mockApi({ ...base, 'GET /api/controls': { body: [] } });
  editor();
  await screen.findByLabelText('Name');
  await userEvent.type(screen.getByLabelText('Name'), 'Draft');
  await click(/All scenarios/);
  expect(screen.getByText(/You have unsaved changes/)).toBeInTheDocument(); expect(onBack).not.toHaveBeenCalled();
  await click('Stay'); expect(screen.queryByText(/You have unsaved changes/)).toBeNull();
  await click(/All scenarios/); await click('Leave without saving'); expect(onBack).toHaveBeenCalledTimes(1);
});

it('is read-only for people who cannot edit, but they can still open earlier runs', async () => {
  const api = mockApi({
    ...base, 'GET /api/controls': { body: [control()] }, 'GET /api/scenarios/s1': { body: detail() }, 'GET /api/scenarios/s1/runs': { body: [runRow()] },
    'GET /api/scenarios/s1/runs/r1': { body: savedRun() },
  });
  editor({ id: 's1', canEdit: false });
  await screen.findByDisplayValue('Phishing attack');
  expect(screen.getByText(/You are viewing this scenario/)).toBeInTheDocument();
  expect(screen.getByLabelText('Name')).toBeDisabled();
  expect(screen.queryByRole('button', { name: 'Save' })).toBeNull();
  await click('Next'); await click('Next'); await click('Next');
  expect(screen.getByRole('button', { name: 'Run simulation' })).toBeDisabled();
  expect(screen.getByText(/Your role \(Viewer\) cannot run simulations/)).toBeInTheDocument();
  await userEvent.click(within(screen.getByText('Earlier runs').closest('.card')!).getByRole('button', { name: /View run/ }));
  expect(await screen.findByText(/On average you can expect to lose about ₦316M a year/)).toBeInTheDocument();
  expect(api.count('PUT /api/scenarios/s1')).toBe(0);
});

it('points to the control library when it is empty', async () => {
  mockApi({ ...base, 'GET /api/controls': { body: [] }, 'GET /api/scenarios/s1': { body: detail({ controls: [] }) }, 'GET /api/scenarios/s1/runs': { body: [] } });
  editor({ id: 's1' });
  await screen.findByDisplayValue('Phishing attack'); await click('Next'); await click('Next');
  expect(screen.getByText(/No controls linked yet/)).toBeInTheDocument();
  await click('Open the control library'); expect(goLib).toHaveBeenCalled();
});
