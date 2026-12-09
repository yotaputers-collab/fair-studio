const SUFFIX: Record<string, number> = { k: 1e3, m: 1e6, b: 1e9 };
const clean = (t: string) => t.trim().replace(/[,\s_]/g, '').replace(/^₦/, '').toLowerCase();

/** Plain number, e.g. "24" or "1,250.5". Returns null if it is not a number. */
export function parseNumber(text: string): number | null {
  const m = /^(\d*\.?\d+)$/.exec(clean(text));
  return m ? Number(m[1]) : null;
}

/** Money, e.g. "30000000", "30,000,000", "30m", "₦1.5b", "12k". */
export function parseAmount(text: string): number | null {
  const m = /^(\d*\.?\d+)([kmb])?$/.exec(clean(text));
  return m ? Number(m[1]) * (m[2] ? SUFFIX[m[2]] : 1) : null;
}

/** Percentage typed as "31" or "31%"; returns a fraction (0.31). */
export function parsePercent(text: string): number | null {
  const m = /^(\d*\.?\d+)%?$/.exec(clean(text));
  return m ? Number(m[1]) / 100 : null;
}

export function naira(x: number): string {
  const a = Math.abs(x);
  if (a >= 1e9) return `₦${(x / 1e9).toFixed(2)}B`;
  if (a >= 1e8) return `₦${Math.round(x / 1e6)}M`;
  if (a >= 1e6) return `₦${(x / 1e6).toFixed(1)}M`;
  if (a >= 1e3) return `₦${Math.round(x / 1e3)}k`;
  return `₦${Math.round(x)}`;
}

export const pct = (x: number, digits = 0) => `${(x * 100).toFixed(digits)}%`;

/** Percentage with up to one decimal and no trailing ".0": 32.5%, 40%. */
export const pctTrim = (x: number) => `${+(x * 100).toFixed(1)}%`;

const trim = (x: number, digits: number) => String(+x.toFixed(digits));
/** The shortest text that reads back as the same amount: 7500000 -> "7.5m", 30000000 -> "30m", 12000 -> "12k". */
export function amountText(x: number): string {
  if (x >= 1e9 && x % 1e6 === 0) return `${trim(x / 1e9, 6)}b`;
  if (x >= 1e6 && x % 1e3 === 0) return `${trim(x / 1e6, 6)}m`;
  if (x >= 1e3 && x % 100 === 0) return `${trim(x / 1e3, 6)}k`;
  return String(x);
}
/** 0.45 -> "45" */
export const pctText = (x: number) => trim(x * 100, 4);
