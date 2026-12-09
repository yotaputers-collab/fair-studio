import { parseAmount, parseNumber, parsePercent } from './format';
import type { FactorKey, SavePayload, Triple } from './types';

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

/** Form state: everything is text while the person types. A blank effect means "use the library's default". */
export interface LinkDraft { control_id: string; tef: string; vuln: string; lm: string; note: string }
export interface EditorDraft {
  code: string; name: string; description: string;
  tef: Triple<string>; vuln: Triple<string>; primary: Triple<string>; secondary: Triple<string>;
  controls: LinkDraft[];
}
export const blankDraft = (): EditorDraft => ({
  code: '', name: '', description: '', tef: ['', '', ''], vuln: ['', '', ''], primary: ['', '', ''], secondary: ['', '', ''], controls: [],
});

export interface Validation { errors: Record<string, string>; warnings: string[]; payload?: SavePayload }

export function validateDraft(d: EditorDraft): Validation {
  const errors: Record<string, string> = {};
  const warnings: string[] = [];
  if (d.code.trim().length > 40) errors.code = 'Keep the ID under 40 characters';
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

  const controls: SavePayload['controls'] = [];
  d.controls.forEach((c, i) => {
    const red = (t: string, k: string): number | null => {
      if (t.trim() === '') return null;
      const v = parsePercent(t);
      if (v === null || v > 1) { errors[`controls.${i}.${k}`] = 'Enter 0 to 100, or leave blank for the library value'; return null; }
      return v;
    };
    controls.push({ control_id: c.control_id, tef_red: red(c.tef, 'tef'), vuln_red: red(c.vuln, 'vuln'), lm_red: red(c.lm, 'lm'), note: c.note.trim() });
    if (c.note.length > 500) errors[`controls.${i}.note`] = 'Keep notes under 500 characters';
  });

  if (Object.keys(errors).length) return { errors, warnings };
  return {
    errors, warnings,
    payload: { code: d.code.trim() || undefined, name: d.name.trim(), description: d.description.trim(),
               tef: nums.tef!, vuln: nums.vuln!, primary: nums.primary!, secondary: nums.secondary!, controls },
  };
}

export interface RunOptions { dist: 'triangular' | 'uniform' | 'pert'; n: string; seed: string; appetite: string }

export function validateRunOptions(o: RunOptions): { errors: Record<string, string>; n?: number; seed?: number; appetite?: number } {
  const errors: Record<string, string> = {};
  const n = parseNumber(o.n);
  if (n === null || !Number.isInteger(n) || n < 100 || n > 200000) errors['settings.n'] = 'Use a whole number from 100 to 200,000';
  let seed: number | undefined;
  if (o.seed.trim() !== '') {
    const v = parseNumber(o.seed);
    if (v === null || !Number.isInteger(v) || v >= 2 ** 31) errors['settings.seed'] = 'Use a whole number below 2,147,483,648, or leave blank';
    else seed = v;
  }
  let appetite: number | undefined;
  if (o.appetite.trim() !== '') {
    const v = parseAmount(o.appetite);
    if (v === null) errors['settings.appetite'] = HINT.amount;
    else appetite = v;
  }
  return { errors, n: n ?? undefined, seed, appetite };
}
