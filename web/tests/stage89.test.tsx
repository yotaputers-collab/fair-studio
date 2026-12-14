import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import HelpPanel from '../src/HelpPanel';
import ReportsPage from '../src/ReportsPage';
import SetupImportPage from '../src/SetupImportPage';
import { detail, fullDash, mockApi, row, runRow } from './helpers';

afterEach(() => vi.unstubAllGlobals());

it('searches the help glossary and opens the assistant', async () => {
  const onAgent = vi.fn();
  render(<HelpPanel onClose={vi.fn()} onAgent={onAgent} onSetup={vi.fn()} />);
  await userEvent.type(screen.getByLabelText('Search help'), 'P90');
  expect(screen.getByText('A bad year: the loss that only 1 year in 10 goes above.')).toBeInTheDocument();
  expect(screen.queryByText('Residual risk')).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: 'Ask the AI assistant' }));
  expect(onAgent).toHaveBeenCalled();
});

it('builds a printable portfolio and scenario report', async () => {
  mockApi({
    'GET /api/dashboard': { body: fullDash() },
    'GET /api/scenarios?include_archived=true': { body: [row()] },
    'GET /api/scenarios/s1': { body: detail() },
    'GET /api/scenarios/s1/runs': { body: [runRow()] },
  });
  render(<ReportsPage projectId="" onSessionEnded={vi.fn()} />);
  expect(await screen.findByText('Portfolio report')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Print or save as PDF' })).toBeInTheDocument();
  expect(await screen.findByText(/Scenario report: SCN-01/)).toBeInTheDocument();
  expect(screen.getByText(/NIST|MFA for all users/)).toBeInTheDocument();
});

it('opens the setup page with the file step and a start-fresh path', async () => {
  mockApi({ 'GET /api/imports': { body: [] } });
  render(<SetupImportPage onSessionEnded={vi.fn()} goScenarios={vi.fn()} />);
  expect(await screen.findByRole('heading', { name: 'Setup & import' })).toBeInTheDocument();
  expect(screen.getByLabelText('Workbook (.xlsx)')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Ask the AI for sector-typical risks' })).toBeInTheDocument();
});
