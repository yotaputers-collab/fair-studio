import { naira, pct } from './format';
import type { SimulateResponse, Summary } from './types';

export const CASES: [string, string][] = [
  ['inherent', 'No controls'],
  ['current', 'Current controls'],
  ['proposed', 'All controls in place'],
];

export const FACTOR_NAMES: Record<string, string> = {
  tef: 'How often it happens', vuln: 'Chance an attempt succeeds', primary: 'Direct loss each time', secondary: 'Knock-on loss each time',
};

export function plainSummary(cur: Summary): string[] {
  const out = [`On average you can expect to lose about ${naira(cur.mean)} a year. One year in ten could cost ${naira(cur.p90)} or more.`];
  if (cur.appetite) {
    const r = cur.mean / cur.appetite;
    out.push(r <= 1 ? `That is within your appetite of ${naira(cur.appetite)}.`
      : `That is about ${r >= 2 ? Math.round(r) : r.toFixed(1)} times your appetite of ${naira(cur.appetite)}.`);
    if (cur.prob_exceed_appetite !== undefined) out.push(`In ${pct(cur.prob_exceed_appetite)} of simulated years the loss was above your appetite.`);
  }
  return out;
}

export function toCsv(res: SimulateResponse): string {
  const rows = ['case,mean,p50,p90,p95,max'];
  for (const [k, label] of CASES) {
    const s = res.results[k];
    if (s) rows.push([label, s.mean, s.p50, s.p90, s.p95, s.max].map((v) => (typeof v === 'number' ? Math.round(v) : v)).join(','));
  }
  rows.push('', `distribution,${res.distribution}`, `iterations,${res.n}`, `seed,${res.seed}`, `engine_version,${res.engine_version}`);
  return rows.join('\n');
}
