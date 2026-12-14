import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, getDashboard, getScenario, listRuns, listScenarios } from './api';
import { Card, LevelPill } from './components';
import { naira, pct } from './format';
import type { Dashboard, RunRow, ScenarioDetail, ScenarioRow } from './types';

interface Props { projectId: string; onSessionEnded: () => void }

const STATUS_TEXT: Record<string, string> = {
  draft: 'Draft', in_review: 'Waiting for review', approved: 'Approved',
  changes_requested: 'Changes requested', rejected: 'Rejected',
};

/** A report page that prints cleanly. One portfolio summary, then one scenario at a time. */
export default function ReportsPage({ projectId, onSessionEnded }: Props) {
  const [dash, setDash] = useState<Dashboard | null>(null);
  const [rows, setRows] = useState<ScenarioRow[]>([]);
  const [selected, setSelected] = useState('');
  const [detail, setDetail] = useState<ScenarioDetail | null>(null);
  const [runs, setRuns] = useState<RunRow[]>([]);
  const [error, setError] = useState('');

  const fail = (e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  };

  const load = useCallback(async () => {
    try {
      const [d, s] = await Promise.all([getDashboard(projectId), listScenarios(projectId, true)]);
      setDash(d); setRows(s); setSelected((old) => old || (s[0]?.id ?? ''));
    } catch (e) { fail(e); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);
  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    let alive = true;
    if (!selected) { setDetail(null); setRuns([]); return; }
    Promise.all([getScenario(selected), listRuns(selected)])
      .then(([d, r]) => { if (alive) { setDetail(d); setRuns(r); } })
      .catch((e) => { if (alive) fail(e); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  if (error) return <div role="alert" className="err block">{error}</div>;
  if (!dash) return <p className="mu">Loading…</p>;

  const p = dash.portfolio;
  const last = runs[0] ?? null;

  return (
    <>
      <div className="head">
        <div><h1>Reports</h1><p className="mu">A short summary per portfolio and per scenario. Use Print to make a PDF.</p></div>
        <button className="btn pri no-print" onClick={() => window.print()}>Print or save as PDF</button>
      </div>

      <Card>
        <h2>Portfolio report</h2>
        <p className="mu small">Organisation: {dash.settings ? 'this organisation' : ''} · {dash.scenarios.length} scenario(s) ·
          {' '}{dash.n.toLocaleString()} simulated years each · {dash.distribution}</p>
        {!p ? <p>The portfolio has no approved scenario yet.</p> : (
          <>
            <table>
              <tbody>
                <tr><th>Expected loss a year</th><td>{naira(p.residual)}</td></tr>
                <tr><th>Without controls</th><td>{naira(p.inherent)}</td></tr>
                <tr><th>Bad year (1 in 10)</th><td>{naira(p.p90)}</td></tr>
                <tr><th>Very bad year (1 in 20)</th><td>{naira(p.p95)}</td></tr>
                <tr><th>Risk appetite</th><td>{naira(p.appetite)} ({p.appetite_status === 'exceeds' ? 'over appetite' : 'within appetite'})</td></tr>
                <tr><th>Controls remove</th><td>{pct(p.effectiveness)} of the expected loss</td></tr>
              </tbody>
            </table>
            <p className="plain-note">The combined 1-in-10 year is {naira(p.p90)}, not the sum of each scenario&apos;s own 1-in-10 figure.</p>
          </>
        )}
      </Card>

      <Card>
        <h2>Scenarios</h2>
        <table>
          <thead><tr><th>Code</th><th>Name</th><th>Status</th><th>Without controls</th><th>Left after controls</th><th>Level</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className={r.id === selected ? '' : 'dim'}>
                <td><button className="link" onClick={() => setSelected(r.id)}>{r.code}</button></td>
                <td>{r.name}</td>
                <td>{STATUS_TEXT[r.status] ?? r.status}</td>
                <td>{r.last_run?.inherent != null ? naira(r.last_run.inherent) : '—'}</td>
                <td>{r.last_run?.residual != null ? naira(r.last_run.residual) : '—'}</td>
                <td>{r.last_run ? <LevelPill level={
                  r.last_run.residual == null ? 'LOW'
                    : r.last_run.residual > dash.settings.level_critical ? 'CRITICAL'
                    : r.last_run.residual > dash.settings.level_high ? 'HIGH'
                    : r.last_run.residual > dash.settings.level_medium ? 'MEDIUM' : 'LOW'
                } /> : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mu small no-print">Select a code to print one scenario report below.</p>
      </Card>

      {detail && (
        <Card>
          <h2>Scenario report: {detail.code} {detail.name}</h2>
          <p className="mu small">Version {detail.version} · {STATUS_TEXT[detail.status] ?? detail.status} · made by {detail.created_by || 'not known'}</p>
          {detail.description && <p>{detail.description}</p>}
          <h3>Ranges</h3>
          <table>
            <thead><tr><th>Factor</th><th>Minimum</th><th>Most likely</th><th>Maximum</th><th>Origin</th></tr></thead>
            <tbody>
              {([['tef', 'How often it happens'], ['vuln', 'Chance an attempt succeeds'], ['primary', 'Direct loss each time'], ['secondary', 'Knock-on loss each time']] as const).map(([k, label]) => (
                <tr key={k}><td>{label}</td>
                  {detail[k].map((v, i) => <td key={i}>{k === 'tef' ? v : k === 'vuln' ? pct(v, 1) : naira(v)}</td>)}
                  <td>{detail.origin?.[k] === 'ai_accepted' ? 'AI, accepted by a person' : detail.origin?.[k] === 'ai_unreviewed' ? 'AI, not reviewed' : 'Your input'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Controls ({detail.controls.length})</h3>
          {detail.controls.length === 0 ? <p className="mu">No controls are linked.</p> : (
            <table>
              <thead><tr><th>Control</th><th>Status</th><th>Fewer attempts</th><th>Fewer successes</th><th>Smaller loss</th></tr></thead>
              <tbody>
                {detail.controls.map((c) => (
                  <tr key={c.control_id}><td><b>{c.code}</b> {c.name}</td><td>{c.status.replace('_', ' ')}</td>
                    <td>{pct(c.effective.tef, 1)}</td><td>{pct(c.effective.vuln, 1)}</td><td>{pct(c.effective.lm, 1)}</td></tr>
                ))}
              </tbody>
            </table>
          )}
          <h3>Last result</h3>
          {!last?.current ? <p className="mu">This scenario has no run yet.</p> : (
            <table>
              <tbody>
                <tr><th>Average a year</th><td>{naira(last.current.mean)}</td></tr>
                <tr><th>Bad year (1 in 10)</th><td>{naira(last.current.p90)}</td></tr>
                <tr><th>Very bad year (1 in 20)</th><td>{naira(last.current.p95)}</td></tr>
                <tr><th>Run</th><td>{new Date(last.created_at).toLocaleString()} · seed {last.seed} · {last.n.toLocaleString()} years</td></tr>
              </tbody>
            </table>
          )}
        </Card>
      )}
    </>
  );
}
