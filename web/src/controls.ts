import type { Status } from './types';

/** 1 - (1-r1)(1-r2)... : how controls combine (same rule as the workbook and the server). */
export function combine(rs: number[]): number {
  return 1 - rs.reduce((left, r) => left * (1 - r), 1);
}

export interface Applied { tef: number; vuln: number; lm: number; status: Status; coverage: number | null }
export interface Reductions { tef: number; vuln: number; lm: number }

/** For display only; the server's numbers are the ones used in results.
 *  'current': implemented controls (partly implemented ones count for their share); 'proposed': every control at full effect. */
export function reductionsFor(items: Applied[], partialShare: number, mode: 'current' | 'proposed'): Reductions {
  const used = mode === 'current' ? items.filter((c) => c.status !== 'not_implemented') : items;
  const k = (c: Applied) => (mode === 'proposed' || c.status !== 'partial' ? 1 : c.coverage ?? partialShare);
  return {
    tef: combine(used.map((c) => c.tef * k(c))),
    vuln: combine(used.map((c) => c.vuln * k(c))),
    lm: combine(used.map((c) => c.lm * k(c))),
  };
}
