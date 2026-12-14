import { vi } from 'vitest';
import type { Me, Member, Role } from '../src/types';

type Reply = { status?: number; body?: unknown };
type Handler = Reply | ((body: any) => Reply);
export interface Call { key: string; body: any; init: RequestInit }

/** Fake server: routes are "METHOD /api/path". Unknown routes fail the test loudly. */
export function mockApi(routes: Record<string, Handler>) {
  const calls: Call[] = [];
  const fn = vi.fn(async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? 'GET'} ${url}`;
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ key, body, init });
    // A route may be written without its query string: "/api/controls" also answers "?project_id=…".
    const bare = (k: string) => k.split('?')[0];
    const h = routes[key] ?? routes[bare(key)];
    if (!h) return new Response(JSON.stringify({ detail: `unmocked ${key}` }), { status: 404 });
    const r = typeof h === 'function' ? h(body) : h;
    return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
  });
  vi.stubGlobal('fetch', fn);
  const bare = (k: string) => k.split('?')[0];
  // An exact key counts only itself. A key without a query string also counts calls that carry a filter.
  const count = (key: string) => {
    const exact = calls.filter((c) => c.key === key).length;
    return exact || calls.filter((c) => bare(c.key) === bare(key)).length;
  };
  return { fn, calls, count };
}

export const me = (role: Role = 'analyst', extra: Partial<Me> = {}): Me => ({
  user: { id: 'u1', email: 'ada@example.test', name: 'Ada' },
  org: { id: 'o1', name: 'Federal Mortgage Bank', role },
  orgs: [{ id: 'o1', name: 'Federal Mortgage Bank', role }],
  must_change_password: false,
  ...extra,
});

export const member = (over: Partial<Member> = {}): Member => ({
  user_id: 'u2', email: 'bola@example.test', name: 'Bola', role: 'analyst', is_active: true, must_change_password: false, created_at: '2026-12-01T00:00:00Z', ...over,
});

export const signedOut = { status: 401, body: { detail: 'not signed in' } };

import type { Control, Dashboard, DashScenario, OrgSettings, RiskProject, RunRow, SavedRun, ScenarioDetail, ScenarioRow, Summary } from '../src/types';

export const project = (over: Partial<RiskProject> = {}): RiskProject => ({
  id: 'p1', name: 'Annual assessment', year: 2026, risk_score: 0, note: '', created_by: 'Ada',
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z', ...over,
});

export const orgSettings: OrgSettings = {
  appetite_annual: 5e7, iterations: 10000, distribution: 'triangular', approval_valid_months: 12,
  level_medium: 5e7, level_high: 2e8, level_critical: 4e8, partial_coverage: 0.5, include_drafts: true,
};
export const control = (over: Partial<Control> = {}): Control => ({
  id: 'c1', code: 'CTRL-003', name: 'MFA for all users', description: '', status: 'not_implemented', tef_red: 0, vuln_red: 0.7, lm_red: 0,
  coverage: null, cost: null, archived: false, used_in: 0, updated_at: '2026-12-01T00:00:00Z', ...over,
});
const summary = (mean: number): Summary => ({ mean, p50: mean * 0.9, p90: mean * 1.8, p95: mean * 2.1, max: mean * 4.5, n: 10000, appetite: 5e7, prob_exceed_appetite: 0.997 });
export const savedRun = (over: Partial<SavedRun> = {}): SavedRun => ({
  engine_version: '0.1.0', distribution: 'triangular', n: 10000, seed: 42,
  results: { inherent: summary(1.298e9), current: summary(315.5e6), proposed: summary(24e6) },
  exceedance_current: [[0, 1], [5e8, 0.2], [1.4e9, 0]], sensitivity_current: { tef: 0.58, vuln: 0.5, primary: 0.6, secondary: 0.07 },
  run_id: 'r1', created_at: '2026-12-02T10:00:00Z', scenario: { id: 's1', code: 'SCN-01', name: 'Phishing attack', version: 1 }, ...over,
});
export const runRow = (over: Partial<RunRow> = {}): RunRow => ({
  run_id: 'r1', version: 1, n: 10000, seed: 42, distribution: 'triangular', created_at: '2026-12-02T10:00:00Z', run_by: 'Ada', current: summary(315.5e6), inherent: summary(1.298e9), ...over,
});
export const detail = (over: Partial<ScenarioDetail> = {}): ScenarioDetail => ({
  id: 's1', project_id: 'p1', code: 'SCN-01', name: 'Phishing attack', description: '', status: 'draft', archived: false, version: 1, current_version: 1, created_by: 'Ada',
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z',
  tef: [8, 24, 52], vuln: [0.12, 0.31, 0.58], primary: [30e6, 80e6, 250e6], secondary: [7.5e6, 12e6, 34e6],
  controls: [{ control_id: 'c1', code: 'CTRL-003', name: 'MFA for all users', status: 'not_implemented', archived: false, coverage: null, note: '',
    tef_red: null, vuln_red: 0.5, lm_red: null, default: { tef: 0, vuln: 0.7, lm: 0 }, effective: { tef: 0, vuln: 0.5, lm: 0 } }], ...over,
});
export const row = (over: Partial<ScenarioRow> = {}): ScenarioRow => ({
  id: 's1', code: 'SCN-01', name: 'Phishing attack', status: 'draft', version: 1, archived: false, updated_at: '2026-12-02T10:00:00Z', created_by: 'Ada',
  last_run: { at: '2026-12-02T10:00:00Z', version: 1, residual: 315.5e6, inherent: 1.298e9, stale: false }, ...over,
});
export const dashScenario = (over: Partial<DashScenario> = {}): DashScenario => ({
  id: 's1', code: 'SCN-01', name: 'Phishing attack', status: 'draft', version: 1, inherent: 1.298e9, residual: 315.5e6, effectiveness: 0.757,
  p90: 563e6, p95: 668e6, level: 'HIGH', controls_level: 'Good', controls_note: '1 of 1 in place', ...over,
});
export const emptyDash = (over: Partial<Dashboard> = {}): Dashboard => ({
  settings: orgSettings, include_drafts: true, excluded: 0, n: 10000, distribution: 'triangular', scenarios: [], portfolio: null,
  next_steps: [], ...over,
});
export const fullDash = (over: Partial<Dashboard> = {}): Dashboard => emptyDash({
  scenarios: [dashScenario(), dashScenario({ id: 's2', code: 'SCN-02', name: 'Ransomware', residual: 2.7e6, inherent: 346e6, effectiveness: 0.99, level: 'LOW' })],
  portfolio: { count: 2, residual: 318.2e6, inherent: 1.644e9, p90: 566e6, p95: 671e6, effectiveness: 0.806, appetite: 5e7, appetite_status: 'exceeds',
               appetite_remaining: -268.2e6, prob_exceed_appetite: 0.997, exceedance: [[0, 1], [1e9, 0]], sum_of_p90: 568e6 }, ...over,
});
