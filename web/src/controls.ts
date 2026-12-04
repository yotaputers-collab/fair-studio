import type { ApiControl } from './types';

/** 1 - (1-r1)(1-r2)... : how controls combine (same rule as the workbook and the server). */
export function combine(rs: number[]): number {
  return 1 - rs.reduce((left, r) => left * (1 - r), 1);
}

export interface Reductions { tef: number; vuln: number; lm: number }

/** For display only; the server's numbers are the ones used in results. 'proposed' = every control at full effect. */
export function reductionsFor(controls: ApiControl[], mode: 'current' | 'proposed'): Reductions {
  const used = mode === 'current' ? controls.filter((c) => c.implemented) : controls;
  const k = (c: ApiControl) => (mode === 'current' ? c.coverage : 1);
  return {
    tef: combine(used.map((c) => c.tef_red * k(c))),
    vuln: combine(used.map((c) => c.vuln_red * k(c))),
    lm: combine(used.map((c) => c.lm_red * k(c))),
  };
}
