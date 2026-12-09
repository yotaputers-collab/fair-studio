import type { ReactNode } from 'react';
import type { Dist, SimulateResponse, Triple } from './types';
import { naira } from './format';
import { CASES, FACTOR_NAMES, plainSummary } from './results';

export function ErrorText({ id, text }: { id: string; text?: string }) {
  return text ? <div id={id} role="alert" className="err">{text}</div> : null;
}

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`card ${className}`}>{children}</div>;
}

/** Small picture of how the three numbers are used. */
export function RangeShape({ values, dist }: { values: Triple<number | null>; dist: Dist }) {
  const [lo, mid, hi] = values;
  if (lo === null || mid === null || hi === null || hi <= lo || mid < lo || mid > hi) return <svg className="shape" aria-hidden="true" />;
  const x = (v: number) => 4 + ((v - lo) / (hi - lo)) * 112;
  const xm = x(mid);
  let d: string;
  if (dist === 'uniform') d = 'M4 32 L4 10 L116 10 L116 32 Z';
  else if (dist === 'pert') d = `M4 32 C ${xm - 25} 32 ${xm - 18} 4 ${xm} 4 C ${xm + 18} 4 ${xm + 25} 32 116 32 Z`;
  else d = `M4 32 L${xm} 4 L116 32 Z`;
  return (
    <svg className="shape" viewBox="0 0 120 36" aria-hidden="true">
      <path d={d} fill="#D9ECEA" stroke="#0F6B6B" strokeWidth="1.5" />
    </svg>
  );
}

export function ExceedanceChart({ points, appetite }: { points: [number, number][]; appetite?: number }) {
  const W = 600, H = 240, L = 48, R = 16, T = 12, B = 34;
  const xmax = points[points.length - 1]?.[0] || 1;
  const sx = (v: number) => L + (v / xmax) * (W - L - R);
  const sy = (p: number) => T + (1 - p) * (H - T - B);
  const line = points.map(([x, p]) => `${sx(x).toFixed(1)},${sy(p).toFixed(1)}`).join(' ');
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Chance of losing more than each amount in a year">
      {[0, 0.25, 0.5, 0.75, 1].map((p) => (
        <g key={p}>
          <line x1={L} x2={W - R} y1={sy(p)} y2={sy(p)} stroke="#E7EBEF" />
          <text x={L - 6} y={sy(p) + 4} textAnchor="end" fontSize="11" fill="#5B6472">{Math.round(p * 100)}%</text>
        </g>
      ))}
      {[0, 0.25, 0.5, 0.75, 1].map((f) => (
        <text key={f} x={sx(f * xmax)} y={H - 12} textAnchor="middle" fontSize="11" fill="#5B6472">{naira(f * xmax)}</text>
      ))}
      <polyline points={line} fill="none" stroke="#0F6B6B" strokeWidth="2.5" />
      {appetite !== undefined && appetite <= xmax && (
        <g>
          <line x1={sx(appetite)} x2={sx(appetite)} y1={T} y2={H - B} stroke="#B42318" strokeDasharray="5 4" />
          <text x={sx(appetite) + 5} y={T + 12} fontSize="11" fill="#B42318">Your appetite</text>
        </g>
      )}
    </svg>
  );
}

export function Results({ res, onRerun }: { res: SimulateResponse; onRerun: () => void }) {
  const cur = res.results.current;
  const sens = res.sensitivity_current;
  const top = sens ? Math.max(...Object.values(sens)) || 1 : 1;
  return (
    <div className="results" aria-live="polite">
      <div className="kpis">
        <Card><div className="mu">Average per year</div><b className="big">{naira(cur.mean)}</b></Card>
        <Card><div className="mu">Bad year (1 in 10)</div><b className="big">{naira(cur.p90)}</b></Card>
        <Card><div className="mu">Very bad year (1 in 20)</div><b className="big">{naira(cur.p95)}</b></Card>
        <Card><div className="mu">Worst simulated year</div><b className="big">{naira(cur.max)}</b></Card>
      </div>
      <Card className="plain"><h3>What this means</h3>{plainSummary(cur).map((t) => <p key={t}>{t}</p>)}</Card>
      <Card>
        <h3>Effect of controls (average per year)</h3>
        <table>
          <thead><tr><th>Case</th><th>Average</th><th>1 in 10</th><th>1 in 20</th></tr></thead>
          <tbody>
            {CASES.filter(([k]) => res.results[k]).map(([k, label]) => (
              <tr key={k}><td>{label}</td><td>{naira(res.results[k].mean)}</td><td>{naira(res.results[k].p90)}</td><td>{naira(res.results[k].p95)}</td></tr>
            ))}
          </tbody>
        </table>
        {res.results.inherent && <p className="mu">Your current controls remove about {naira(res.results.inherent.mean - cur.mean)} of expected yearly loss.</p>}
      </Card>
      {res.exceedance_current && (
        <Card><h3>Chance of losing more than each amount</h3><ExceedanceChart points={res.exceedance_current} appetite={cur.appetite} /></Card>
      )}
      {sens && (
        <Card>
          <h3>What drives the result</h3>
          {Object.entries(sens).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
            <div className="bar" key={k}><span>{FACTOR_NAMES[k] ?? k}</span><i style={{ width: `${Math.round((v / top) * 100)}%` }} /></div>
          ))}
          <p className="mu">The factors at the top matter most. Tightening their ranges with better evidence changes the result most.</p>
        </Card>
      )}
      <Card className="runinfo">
        <span>Simulation: {res.n.toLocaleString()} years, {res.distribution}, seed {res.seed}, engine {res.engine_version}</span>
        <span className="row">
          <button className="btn" onClick={onRerun}>Run again</button>
          <a className="btn" download="fair-results.csv" href={`data:text/csv;charset=utf-8,${encodeURIComponent(toCsvLocal(res))}`}>Download CSV</a>
        </span>
      </Card>
    </div>
  );
}

import { toCsv } from './results';
const toCsvLocal = toCsv;

export function LevelPill({ level }: { level: string }) {
  return <span className={`pill lvl-${level.toLowerCase()}`}>{level}</span>;
}
