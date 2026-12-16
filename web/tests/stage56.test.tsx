import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import HealthStep from '../src/HealthStep';
import RiskSuggestPanel from '../src/RiskSuggestPanel';
import type { RiskCandidate } from '../src/types';
import { detail, mockApi } from './helpers';

afterEach(() => vi.unstubAllGlobals());

const candidate: RiskCandidate = {
  id: 1, name: 'Supplier leaks customer records', description: 'A vendor sends data to the wrong place.',
  asset: 'Customer database', actor: 'Careless supplier staff', relevance: 'high',
  control_gap: 'No vendor data rules', regulator: 'NDPA 2023', overlap: 'none',
  fills: ['tef', 'vuln'], needs: ['Incident count'], ranges: { tef: [1, 2, 4], vuln: [0.1, 0.2, 0.3],
    primary: [1e6, 2e6, 4e6], secondary: [0, 1e5, 5e5] },
  status: 'new', scenario_id: null, overlap_scenario_id: null, overlap_code: '', drafted_code: '',
  created_at: '2026-12-11T00:00:00Z', created_by: 'Ada',
};

const healthBody = (ready: boolean) => ({ scenario_id: 's1', version: 1, ready, checks: [
  { key: 'ai_values', status: 'fix', title: 'AI values not reviewed', detail: 'Look at each one.', action: 'review' },
  { key: 'ranges', status: 'ok', title: 'Ranges are in order', detail: 'Good.', action: null },
] });

const healthStep = (props: Partial<{ ready: boolean; status: string; dirty: boolean }> = {}) => {
  const goStep = vi.fn(), goLibrary = vi.fn(), onSave = vi.fn(async () => detail()), onReload = vi.fn(async () => {});
  mockApi({ 'GET /api/scenarios/s1/health': { body: healthBody(props.ready ?? false) },
    'POST /api/scenarios/s1/submit': { body: detail({ status: 'in_review' }) } });
  render(<HealthStep scenarioId="s1" version={1} status={props.status ?? 'draft'} canEdit roleLabel="Analyst"
    dirty={props.dirty ?? false} result={null} onSave={onSave} onReload={onReload} onSessionEnded={vi.fn()}
    goLibrary={goLibrary} goStep={goStep} />);
  return { goStep, goLibrary };
};

it('lists health checks, sends a fix to the right step and blocks submit', async () => {
  // The fix item is a "review" action, so submit must stay disabled.
  const { goStep } = healthStep();
  expect(await screen.findByText('AI values not reviewed')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Submit for review' })).toBeDisabled();
  await userEvent.click(screen.getByRole('button', { name: 'Review now' }));
  expect(goStep).toHaveBeenCalledWith(1);
});

it('submits a ready scenario and tells the person what happens next', async () => {
  const api = mockApi({ 'GET /api/scenarios/s1/health': { body: { ...healthBody(true), checks: [
      { key: 'ai_values', status: 'ok', title: 'Every value has a person\'s origin', detail: 'Good.', action: null }] } },
    'POST /api/scenarios/s1/submit': { body: detail({ status: 'in_review' }) } });
  render(<HealthStep scenarioId="s1" version={1} status="draft" canEdit roleLabel="Analyst" dirty={false} result={null}
    onSave={vi.fn(async () => detail())} onReload={vi.fn(async () => {})} onSessionEnded={vi.fn()}
    goLibrary={vi.fn()} goStep={vi.fn()} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Submit for review' }));
  expect(await screen.findByText(/Sent for review/)).toBeInTheDocument();
  expect(api.count('POST /api/scenarios/s1/submit')).toBe(1);
});

it('shows risk suggestions with the reason, and drafts the chosen one', async () => {
  const onDrafted = vi.fn();
  const api = mockApi({
    'GET /api/risk-candidates': { body: [candidate] },
    'POST /api/risk-candidates/1/draft': { status: 201, body: detail({ code: 'SCN-09' }) },
  });
  render(<RiskSuggestPanel projectId="" canEdit onDrafted={onDrafted} onUseName={vi.fn()} onSessionEnded={vi.fn()} />);
  expect(await screen.findByText('Supplier leaks customer records')).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Why this one' }));
  expect(screen.getByText('No vendor data rules')).toBeInTheDocument();
  await userEvent.click(screen.getByLabelText('Choose Supplier leaks customer records'));
  await userEvent.click(screen.getByRole('button', { name: /Draft selected/ }));
  expect(api.count('POST /api/risk-candidates/1/draft')).toBe(1);
  expect(onDrafted).toHaveBeenCalledWith(expect.objectContaining({ code: 'SCN-09' }));
});
