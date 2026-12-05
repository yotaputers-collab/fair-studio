import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import Wizard from '../src/Wizard';
import { toCsv } from '../src/results';

const summary = (mean: number) => ({ mean, p50: mean * 0.9, p90: mean * 1.8, p95: mean * 2.1, max: mean * 4.5, n: 10000, appetite: 5e7, prob_exceed_appetite: 0.997 });
const reply = {
  engine_version: '0.1.0', distribution: 'triangular', n: 10000, seed: 42,
  results: { inherent: summary(1.298e9), current: summary(315.5e6), proposed: summary(24e6) },
  exceedance_current: [[0, 1], [5e8, 0.2], [1.4e9, 0]],
  sensitivity_current: { tef: 0.58, vuln: 0.5, primary: 0.6, secondary: 0.07 },
};
const fetchMock = vi.fn();
beforeEach(() => { fetchMock.mockReset(); fetchMock.mockResolvedValue(new Response(JSON.stringify(reply), { status: 200 })); vi.stubGlobal('fetch', fetchMock); });
afterEach(() => vi.unstubAllGlobals());

const ended = vi.fn();
const App = ({ canRun = true }: { canRun?: boolean }) => <Wizard canRun={canRun} roleLabel="Viewer" onSessionEnded={ended} />;
beforeEach(() => ended.mockReset());
const next = () => userEvent.click(screen.getByRole('button', { name: 'Next' }));

it('walks through the wizard and shows plain-language results', async () => {
  render(<App />);
  await userEvent.click(screen.getByRole('button', { name: /Load example/ }));
  await next(); await next(); await next();
  await userEvent.click(screen.getByRole('button', { name: 'Run simulation' }));
  expect(await screen.findByText(/On average you can expect to lose about ₦316M a year/)).toBeInTheDocument();
  expect(screen.getByText(/about 6 times your appetite of ₦50\.0M/)).toBeInTheDocument();
  const body = JSON.parse(fetchMock.mock.calls[0][1].body);
  expect(fetchMock.mock.calls[0][0]).toBe('/api/simulate');
  expect(fetchMock.mock.calls[0][1].headers['X-Requested-With']).toBe('fairstudio');
  expect(fetchMock.mock.calls[0][1].credentials).toBe('same-origin');
  expect(body).toMatchObject({ dist: 'triangular', n: 10000, appetite: 50e6 });
  expect(body.scenario.vuln).toEqual([0.12, 0.31, 0.58]);
  expect(body.scenario.controls).toHaveLength(5);
  expect(screen.getByText(/seed 42/)).toBeInTheDocument();
  expect(screen.getByRole('img', { name: /Chance of losing more than/ })).toBeInTheDocument();
});

it('blocks a bad input, explains why and stays on the step', async () => {
  render(<App />);
  await userEvent.click(screen.getByRole('button', { name: /Load example/ }));
  await next();
  const field = screen.getByLabelText('Maximum', { selector: '#vuln-2' });
  await userEvent.clear(field); await userEvent.type(field, '150');
  await next();
  expect(screen.getByText('A chance cannot be above 100%')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'How big, how often?' })).toBeInTheDocument();
});

it('needs a name before moving on', async () => {
  render(<App />);
  await next();
  expect(screen.getAllByRole('alert').length).toBe(2);
  expect(screen.getByRole('heading', { name: 'What could go wrong?' })).toBeInTheDocument();
});

it('asks the app to sign in again when the session has ended', async () => {
  fetchMock.mockResolvedValue(new Response('{"detail":"not signed in"}', { status: 401 }));
  render(<App />);
  await userEvent.click(screen.getByRole('button', { name: /Load example/ }));
  await next(); await next(); await next();
  await userEvent.click(screen.getByRole('button', { name: 'Run simulation' }));
  await vi.waitFor(() => expect(ended).toHaveBeenCalledTimes(1));
});

it('explains why a viewer cannot run the simulation', async () => {
  render(<App canRun={false} />);
  await userEvent.click(screen.getByRole('button', { name: /Load example/ }));
  await next(); await next(); await next();
  expect(screen.getByRole('button', { name: 'Run simulation' })).toBeDisabled();
  expect(screen.getByText(/Your role \(Viewer\) cannot run simulations/)).toBeInTheDocument();
});

it('warns that uniform ignores "most likely" and can add and remove controls', async () => {
  render(<App />);
  await userEvent.click(screen.getByRole('button', { name: /Load example/ }));
  await next(); await next();
  await userEvent.click(screen.getByRole('button', { name: '+ Add control' }));
  expect(screen.getAllByRole('button', { name: /Remove control/ })).toHaveLength(6);
  await userEvent.click(screen.getByRole('button', { name: 'Remove control 6' }));
  expect(screen.getAllByRole('button', { name: /Remove control/ })).toHaveLength(5);
  expect(screen.getByText(/Today: fewer attempts 32\.5%, fewer successes 40%, smaller loss 40%/)).toBeInTheDocument();
  await next();
  const uniform = screen.getByRole('radio', { name: /Uniform/ });
  expect(within(uniform.closest('label')!).getByText(/ignores "most likely"/, { exact: false })).toBeTruthy();
});

it('exports a CSV with the run details', () => {
  const csv = toCsv(reply as never);
  expect(csv).toContain('Current controls,315500000');
  expect(csv).toContain('seed,42');
});
