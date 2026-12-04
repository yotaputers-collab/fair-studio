import { parseAmount, parseNumber, parsePercent } from './format';
import type { ApiControl, ApiScenario, FactorKey, ScenarioDraft, Settings, SimulateRequest, Triple } from './types';

export const FACTORS: { key: FactorKey; label: string; kind: 'count' | 'percent' | 'amount' }[] = [
  { key: 'tef', label: 'How often it happens', kind: 'count' },
  { key: 'vuln', label: 'Chance an attempt succeeds', kind: 'percent' },
  { key: 'primary', label: 'Direct loss each time', kind: 'amount' },
  { key: 'secondary', label: 'Knock-on loss each time', kind: 'amount' },
];
const PARSE = { count: parseNumber, percent: parsePercent, amount: parseAmount };
const HINT = {
  count: 'Enter a number, for example 24',
  percent: 'Enter a percentage from 0 to 100, for example 31',
  amount: 'Enter an amount such as 30,000,000 or 30m',
};
const COL = ['minimum', 'most likely', 'maximum'];

export interface Validation { errors: Record<string, string>; warnings: string[]; scenario?: ApiScenario }

export function validateScenario(d: ScenarioDraft, partialPct: string): Validation {
  const errors: Record<string, string> = {};
  const warnings: string[] = [];
  if (!d.id.trim()) errors.id = 'Give the scenario an ID, for example SCN-01';
  else if (d.id.trim().length > 40) errors.id = 'Keep the ID under 40 characters';
  if (!d.name.trim()) errors.name = 'Give the scenario a name';
  else if (d.name.trim().length > 200) errors.name = 'Keep the name under 200 characters';

  const nums: Partial<Record<FactorKey, Triple<number>>> = {};
  for (const f of FACTORS) {
    const vals = d[f.key].map((t, i) => {
      const v = PARSE[f.kind](t);
      if (v === null) errors[`${f.key}.${i}`] = HINT[f.kind];
      else if (f.kind === 'percent' && v > 1) errors[`${f.key}.${i}`] = 'A chance cannot be above 100%';
      return v;
    });
    if (vals.every((v): v is number => v !== null)) {
      const [lo, mid, hi] = vals;
      if (lo > mid) errors[`${f.key}.1`] = `Most likely cannot be below the ${COL[0]}`;
      else if (mid > hi) errors[`${f.key}.2`] = `The ${COL[2]} cannot be below most likely`;
      else {
        nums[f.key] = [lo, mid, hi];
        if (lo === hi) warnings.push(`${f.label}: minimum and maximum are equal, so this factor has no uncertainty.`);
      }
    }
  }

  const partial = parsePercent(partialPct);
  if (partial === null || partial > 1) errors['settings.partialPct'] = 'Enter a percentage from 0 to 100';

  const controls: ApiControl[] = [];
  d.controls.forEach((c, i) => {
    if (!c.name.trim()) errors[`controls.${i}.name`] = 'Name the control';
    const red = (t: string, k: string) => {
      if (t.trim() === '') return 0; // blank means no effect
      const v = parsePercent(t);
      if (v === null || v > 1) { errors[`controls.${i}.${k}`] = 'Enter 0 to 100'; return 0; }
      return v;
    };
    const tef = red(c.tef, 'tef'), vuln = red(c.vuln, 'vuln'), lm = red(c.lm, 'lm');
    controls.push({
      id: c.id.trim() || `C${i + 1}`, name: c.name.trim(), tef_red: tef, vuln_red: vuln, lm_red: lm,
      implemented: c.status !== 'not_implemented', coverage: c.status === 'partial' ? partial ?? 0.5 : 1,
    });
  });

  if (Object.keys(errors).length) return { errors, warnings };
  const scenario: ApiScenario = {
    id: d.id.trim(), name: d.name.trim(),
    tef: nums.tef!, vuln: nums.vuln!, primary: nums.primary!, secondary: nums.secondary!, controls,
  };
  return { errors, warnings, scenario };
}

export function validateSettings(s: Settings): { errors: Record<string, string>; n?: number; seed?: number; appetite?: number } {
  const errors: Record<string, string> = {};
  const n = parseNumber(s.n);
  if (n === null || !Number.isInteger(n) || n < 100 || n > 200000) errors['settings.n'] = 'Use a whole number from 100 to 200,000';
  let seed: number | undefined;
  if (s.seed.trim() !== '') {
    const v = parseNumber(s.seed);
    if (v === null || !Number.isInteger(v) || v >= 2 ** 31) errors['settings.seed'] = 'Use a whole number below 2,147,483,648, or leave blank';
    else seed = v;
  }
  let appetite: number | undefined;
  if (s.appetite.trim() !== '') {
    const v = parseAmount(s.appetite);
    if (v === null) errors['settings.appetite'] = HINT.amount;
    else appetite = v;
  }
  return { errors, n: n ?? undefined, seed, appetite };
}

export function buildRequest(scenario: ApiScenario, s: Settings): { request?: SimulateRequest; errors: Record<string, string> } {
  const v = validateSettings(s);
  if (Object.keys(v.errors).length || v.n === undefined) return { errors: v.errors };
  return { errors: {}, request: { scenario, n: v.n, dist: s.dist, seed: v.seed, appetite: v.appetite } };
}
