import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import AgentWorkspace from '../src/AgentWorkspace';
import { mockApi, row } from './helpers';

afterEach(() => vi.unstubAllGlobals());

it('answers a question with a tool chip, a basis, a caveat and a pending approval', async () => {
  const api = mockApi({
    'GET /api/skills': { body: [{ name: 'context-asset-insights', description: 'Read the context and assets.', tools: ['control.lookup'] }] },
    'GET /api/scenarios': { body: [row()] },
    'POST /api/agent/ask': { body: {
      messages: ['MFA is not in place for all staff.'],
      suggestions: [{ kind: 'control', target: 'IA-2 Identification and Authentication', value: { vuln_red: 0.45 }, confidence: 'medium',
        basis: [{ source_type: 'standard', reference: 'NIST SP 800-53 IA-2', note: 'second factor', url: 'https://example.test/ia-2', retrieved_at: '2026-12-11' }],
        gaps: ['No sign-in statistics for this organisation'] }],
      pending: [{ id: 7, tool: 'control.propose_add', status: 'pending', args: {}, reason: 'Add MFA to the library',
        scenario_code: 'SCN-01', result: null, proposed_by: 'Ada', created_at: '2026-12-11T00:00:00Z', decided_by: null, decided_at: null }],
      trace: [{ type: 'run_started', tool: '', target: '', reason: '', ts: '' },
        { type: 'tool_run', tool: 'control.lookup', target: '', reason: '', ts: '' },
        { type: 'change_proposed', tool: 'control.propose_add', target: '', reason: '', ts: '' },
        { type: 'run_finished', tool: '', target: '', reason: '', ts: '' }],
      denied: [], search_ready: true } },
    'POST /api/ai/changes/7/approve': { body: { id: 7, tool: 'control.propose_add', status: 'approved', args: {}, reason: 'Add MFA',
      scenario_code: 'SCN-01', result: { code: 'CTL-9' }, proposed_by: 'Ada', created_at: '2026-12-11T00:00:00Z', decided_by: 'Ada', decided_at: '2026-12-11T00:00:00Z' } },
  });
  render(<AgentWorkspace projectId="" canEdit onSessionEnded={vi.fn()} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Do we have MFA for all staff?' }));
  expect(await screen.findByText('MFA is not in place for all staff.')).toBeInTheDocument();
  expect(screen.getByText('control.lookup')).toBeInTheDocument();            // tool chip
  expect(screen.getByText('Used control.lookup (looked up a control)')).toBeInTheDocument();
  expect(screen.getByText(/NIST SP 800-53 IA-2/)).toBeInTheDocument();       // source line
  expect(screen.getByText(/No sign-in statistics/)).toBeInTheDocument();     // caveat line
  expect(screen.getByText('Add MFA to the library')).toBeInTheDocument();    // pending card

  await userEvent.click(screen.getByRole('button', { name: 'Approve' }));
  expect(api.count('POST /api/ai/changes/7/approve')).toBe(1);
  expect(await screen.findByText('Change approved and applied.')).toBeInTheDocument();
});
