import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, AuthError, listRiskProjects } from './api';
import { Card } from './components';
import { naira } from './format';
import type { RiskProject } from './types';

interface Props { onSessionEnded: () => void; goProjects: () => void }

interface YearGroup { year: number; score: number; projects: RiskProject[] }

/** A change with its sign, e.g. "+₦5.0M" or "-₦2.0M". */
const signed = (x: number) => `${x > 0 ? '+' : ''}${naira(x)}`;

/** A small picture of the total score each year: one point per year, joined in year order. */
function TrendChart({ points }: { points: { year: number; score: number }[] }) {
  const W = 640, H = 220, L = 64, R = 20, T = 16, B = 36;
  const max = Math.max(...points.map((p) => p.score), 1);
  const min = Math.min(...points.map((p) => p.score), 0);
  const span = max - min || 1;
  const sx = (i: number) => L + (points.length === 1 ? (W - L - R) / 2 : (i / (points.length - 1)) * (W - L - R));
  const sy = (v: number) => T + (1 - (v - min) / span) * (H - T - B);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Total risk score by year">
      {[0, 0.5, 1].map((f) => (
        <g key={f}>
          <line x1={L} x2={W - R} y1={sy(min + f * span)} y2={sy(min + f * span)} stroke="#E7EBEF" />
          <text x={L - 6} y={sy(min + f * span) + 4} textAnchor="end" fontSize="11" fill="#5B6472">
            {naira(min + f * span)}
          </text>
        </g>
      ))}
      <polyline points={points.map((p, i) => `${sx(i)},${sy(p.score)}`).join(' ')} fill="none" stroke="#0F6B6B" strokeWidth="2.5" />
      {points.map((p, i) => (
        <g key={p.year}>
          <circle cx={sx(i)} cy={sy(p.score)} r="4" fill="#0F6B6B" />
          <text x={sx(i)} y={H - 12} textAnchor="middle" fontSize="11" fill="#5B6472">{p.year}</text>
          <text x={sx(i)} y={sy(p.score) - 10} textAnchor="middle" fontSize="11" fill="#1D2433">{naira(p.score)}</text>
        </g>
      ))}
    </svg>
  );
}

export default function RiskTrendsPage({ onSessionEnded, goProjects }: Props) {
  const [rows, setRows] = useState<RiskProject[] | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      setRows(await listRiskProjects());
    } catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }, [onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  /** One total for each year: the sum of the projects saved for that year. */
  const groups = useMemo<YearGroup[]>(() => {
    const map = new Map<number, RiskProject[]>();
    for (const p of rows ?? []) {
      const list = map.get(p.year) ?? [];
      list.push(p);
      map.set(p.year, list);
    }
    return [...map.entries()]
      .sort((a, b) => a[0] - b[0])
      .map(([year, projects]) => ({
        year,
        projects: [...projects].sort((a, b) => b.risk_score - a.risk_score),
        score: projects.reduce((sum, p) => sum + p.risk_score, 0),
      }));
  }, [rows]);

  const latest = groups[groups.length - 1];
  const first = groups[0];
  const movement = groups.length > 1 ? latest.score - first.score : null;
  /** Each year with its change from the year before it. */
  const years = groups.map((g, i) => ({ ...g, diff: i > 0 ? g.score - groups[i - 1].score : null }));

  return (
    <>
      <div className="head"><div><h1>Risk trends</h1>
        <p className="mu">The total score for each year, from your risk projects. Compare the years to see whether the organisation&apos;s risk is falling or rising, and read why.</p></div></div>
      {error && <div role="alert" className="err block">{error}</div>}

      {rows === null ? <p className="mu">Loading…</p> : rows.length === 0 ? (
        <Card><h3>No project is recorded yet</h3>
          <p className="mu">The trends report reads your projects. Create a project for each year&apos;s assessment, then come back here.</p>
          <button className="btn pri" type="button" onClick={goProjects}>Go to risk projects</button></Card>
      ) : (
        <>
          <div className="kpis">
            <Card><div className="mu">Latest year</div><b className="big">{latest.year}</b></Card>
            <Card><div className="mu">Total in {latest.year}</div><b className="big">{naira(latest.score)}</b></Card>
            <Card><div className="mu">Projects</div><b className="big">{rows.length}</b></Card>
            <Card><div className="mu">Change since {first.year}</div>
              <b className="big">{movement === null ? '—' : signed(movement)}</b></Card>
          </div>
          {movement !== null && (
            <div role="status" className="note">
              {movement < 0
                ? `Risk is lower than in ${first.year} by ${naira(Math.abs(movement))}.`
                : movement > 0
                  ? `Risk is higher than in ${first.year} by ${naira(movement)}. Check the reasons in the table below.`
                  : `The total score is the same as in ${first.year}.`}
            </div>
          )}
          <Card><h3>Total score by year</h3><TrendChart points={groups.map((g) => ({ year: g.year, score: g.score }))} /></Card>
          <Card>
            <h3>Year by year</h3>
            <table>
              <thead><tr><th>Year</th><th>Projects</th><th>Total score</th><th>Change</th></tr></thead>
              <tbody>
                {[...years].reverse().map((g) => (
                  <tr key={g.year}>
                    <td>{g.year}</td>
                    <td>{g.projects.length}</td>
                    <td>{naira(g.score)}</td>
                    <td>{g.diff === null ? '—' : signed(g.diff)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          {[...years].reverse().map((g) => (
            <Card key={g.year}>
              <h3>{g.year}: {naira(g.score)}</h3>
              <table>
                <thead><tr><th>Project</th><th>Risk score</th><th>Why</th></tr></thead>
                <tbody>
                  {g.projects.map((p) => (
                    <tr key={p.id}>
                      <td>{p.name}</td>
                      <td>{naira(p.risk_score)}</td>
                      <td>{p.note || <span className="mu">No reason recorded</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          ))}
          <Card><p className="mu">To add or change a project, open Risk projects.</p>
            <button className="btn" type="button" onClick={goProjects}>Go to risk projects</button></Card>
        </>
      )}
    </>
  );
}
