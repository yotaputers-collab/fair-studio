import type { ControlDraft, ScenarioDraft, Settings } from './types';

let counter = 0;
export const newKey = () => `k${++counter}`;

export const blankControl = (): ControlDraft => ({ key: newKey(), id: '', name: '', tef: '', vuln: '', lm: '', status: 'not_implemented' });

export const blankScenario = (): ScenarioDraft => ({
  id: '', name: '', tef: ['', '', ''], vuln: ['', '', ''], primary: ['', '', ''], secondary: ['', '', ''], controls: [],
});

export const defaultSettings: Settings = { dist: 'triangular', n: '10000', seed: '', appetite: '50m', partialPct: '50' };

/** SCN-01 from the workbook. */
export function exampleScenario(): ScenarioDraft {
  const c = (id: string, name: string, tef: string, vuln: string, lm: string, status: ControlDraft['status']): ControlDraft =>
    ({ key: newKey(), id, name, tef, vuln, lm, status });
  return {
    id: 'SCN-01', name: 'Phishing attack: staff credential theft',
    tef: ['8', '24', '52'], vuln: ['12', '31', '58'], primary: ['30m', '80m', '250m'], secondary: ['7.5m', '12m', '34m'],
    controls: [
      c('CTRL-015', 'O365 Advanced Threat Protection', '45', '20', '10', 'not_implemented'),
      c('CTRL-003', 'MFA for all users', '0', '70', '0', 'not_implemented'),
      c('CTRL-004', 'Security awareness training', '25', '25', '0', 'implemented'),
      c('CTRL-005', 'Phishing simulation program', '20', '20', '0', 'not_implemented'),
      c('CTRL-011', 'Incident response plan', '10', '20', '40', 'implemented'),
    ],
  };
}
