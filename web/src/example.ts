import type { Status } from './types';

/** SCN-01 and its five controls, from the workbook (used by the "Load example" button). */
export const EXAMPLE_CONTROLS: { code: string; name: string; status: Status; tef_red: number; vuln_red: number; lm_red: number }[] = [
  { code: 'CTRL-015', name: 'O365 Advanced Threat Protection', status: 'not_implemented', tef_red: 0.45, vuln_red: 0.2, lm_red: 0.1 },
  { code: 'CTRL-003', name: 'MFA for all users', status: 'not_implemented', tef_red: 0, vuln_red: 0.7, lm_red: 0 },
  { code: 'CTRL-004', name: 'Security awareness training', status: 'implemented', tef_red: 0.25, vuln_red: 0.25, lm_red: 0 },
  { code: 'CTRL-005', name: 'Phishing simulation program', status: 'not_implemented', tef_red: 0.2, vuln_red: 0.2, lm_red: 0 },
  { code: 'CTRL-011', name: 'Incident response plan', status: 'implemented', tef_red: 0.1, vuln_red: 0.2, lm_red: 0.4 },
];

export const EXAMPLE_SCENARIO = {
  name: 'Phishing attack: staff credential theft',
  description: 'Staff credentials are stolen through phishing emails.',
  tef: ['8', '24', '52'] as [string, string, string],
  vuln: ['12', '31', '58'] as [string, string, string],
  primary: ['30m', '80m', '250m'] as [string, string, string],
  secondary: ['7.5m', '12m', '34m'] as [string, string, string],
};

export const STATUS_LABEL: Record<Status, string> = { implemented: 'Implemented', partial: 'Partly implemented', not_implemented: 'Not implemented' };
