import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, AuthError, listRiskAssessments, saveRiskAssessment } from './api';
import { Card, ErrorText } from './components';
import { naira, parseAmount } from './format';
import type { RiskAssessment } from './types';

interface Props { canEdit: boolean; onSessionEnded: () => void }

/** A small picture of the score each year: one point per assessment, joined in year order. */
function TrendChart({ rows }: { rows: RiskAssessment[] }) {
  const W = 640, H = 220, L = 64, R = 20, T = 16, B = 36;
  const max = Math.max(...rows.map((r) => r.risk_score), 1);
  const min = Math.min(...rows.map((r) => r.risk_score), 0);
  const span = max - min || 1;
  const sx = (i: number) => L + (rows.length === 1 ? (W - L - R) / 2 : (i / (rows.length - 1)) * (W - L - R));
  const sy = (v: number) => T + (1 - (v - min) / span) * (H - T - B);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Risk score by year">
      {[0, 0.5, 1].map((f) => (
        <g key={f}>
          <line x1={L} x2={W - R} y1={sy(min + f * span)} y2={sy(min + f * span)} stroke="#E7EBEF" />
          <text x={L - 6} y={sy(min + f * span) + 4} textAnchor="end" fontSize="11" fill="#5B6472">
            {naira(min + f * span)}
          </text>
        </g>
      ))}
      <polyline points={rows.map((r, i) => `${sx(i)},${sy(r.risk_score)}`).join(' ')} fill="none" stroke="#0F6B6B" strokeWidth="2.5" />
      {rows.map((r, i) => (
        <g key={r.id}>
          <circle cx={sx(i)} cy={sy(r.risk_score)} r="4" fill="#0F6B6B" />
          <text x={sx(i)} y={H - 12} textAnchor="middle" fontSize="11" fill="#5B6472">{r.year}</text>
          <text x={sx(i)} y={sy(r.risk_score) - 10} textAnchor="middle" fontSize="11" fill="#1D2433">{naira(r.risk_score)}</text>
        </g>
      ))}
    </svg>
  );
}

export default function RiskTrendsPage({ canEdit, onSessionEnded }: Props) {
  const [rows, setRows] = useState<RiskAssessment[] | null>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [score, setScore] = useState('');
  const [note, setNote] = useState('');
  const [fieldError, setFieldError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setRows(await listRiskAssessments());
    } catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }, [onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  const ordered = useMemo(() => [...(rows ?? [])].sort((a, b) => a.year - b.year), [rows]);
  const latest = ordered[ordered.length - 1];
  const first = ordered[0];
  const movement = latest && first && ordered.length > 1 ? latest.risk_score - first.risk_score : null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setMessage(''); setFieldError('');
    const y = Number(year);
    if (!Number.isInteger(y) || y < 2020 || y > 2100) { setFieldError('Enter a year from 2020 to 2100.'); return; }
    const value = parseAmount(score);
    if (value === null) { setFieldError('Enter an amount such as 30m. This is the average yearly loss from the dashboard.'); return; }
    setBusy(true);
    try {
      await saveRiskAssessment({ year: y, risk_score: value, note: note.trim() });
      setMessage(`The assessment for ${y} is saved.`);
      setScore(''); setNote('');
      await load();
    } catch (err) {
      if (err instanceof AuthError) { onSessionEnded(); return; }
      setFieldError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="head"><div><h1>Risk trends</h1>
        <p className="mu">One risk score a year. Compare the years to see whether the organisation&apos;s risk is falling or rising, and read why.</p></div></div>
      {error && <div role="alert" className="err block">{error}</div>}

      {rows === null ? <p className="mu">Loading…</p> : rows.length === 0 ? (
        <Card><h3>No assessment is recorded yet</h3>
          <p className="mu">Record the first one below. Use the average yearly loss that the dashboard shows, and write what changed this year.</p></Card>
      ) : (
        <>
          <div className="kpis">
            <Card><div className="mu">Latest year</div><b className="big">{latest.year}</b></Card>
            <Card><div className="mu">Latest score</div><b className="big">{naira(latest.risk_score)}</b></Card>
            <Card><div className="mu">Assessments</div><b className="big">{rows.length}</b></Card>
            <Card><div className="mu">Change since {first.year}</div>
              <b className="big">{movement === null ? '—' : `${movement > 0 ? '+' : ''}${naira(movement)}`}</b></Card>
          </div>
          {movement !== null && (
            <div role="status" className="note">
              {movement < 0
                ? `Risk is lower than in ${first.year} by ${naira(Math.abs(movement))}.`
                : movement > 0
                  ? `Risk is higher than in ${first.year} by ${naira(movement)}. Check the reasons in the table below.`
                  : `The score is the same as in ${first.year}.`}
            </div>
          )}
          <Card><h3>Score by year</h3><TrendChart rows={ordered} /></Card>
          <Card>
            <h3>Year by year</h3>
            <table>
              <thead><tr><th>Year</th><th>Score</th><th>Change</th><th>Why</th></tr></thead>
              <tbody>
                {[...ordered].reverse().map((r, i, all) => {
                  const prev = all[i + 1];
                  const diff = prev ? r.risk_score - prev.risk_score : null;
                  return (
                    <tr key={r.id}>
                      <td>{r.year}</td>
                      <td>{naira(r.risk_score)}</td>
                      <td>{diff === null ? '—' : `${diff > 0 ? '+' : ''}${naira(diff)}`}</td>
                      <td>{r.note || <span className="mu">No reason recorded</span>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Card>
        </>
      )}

      {canEdit && (
        <Card>
          <h3>Record an assessment</h3>
          <p className="mu small">A person saves each score. The AI never writes one. If you save the same year again, it replaces that year.</p>
          {message && <div role="status" className="note">{message}</div>}
          <form onSubmit={submit} aria-label="Record a risk assessment">
            <div className="triple">
              <div><label htmlFor="ra-year">Year</label>
                <input id="ra-year" inputMode="numeric" value={year} onChange={(e) => setYear(e.target.value)} /></div>
              <div><label htmlFor="ra-score">Risk score (₦ a year)</label>
                <input id="ra-score" value={score} onChange={(e) => setScore(e.target.value)} placeholder="e.g. 30m" /></div>
            </div>
            <div><label htmlFor="ra-note">Why did it move?</label>
              <textarea id="ra-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={3}
                placeholder="For example: we closed two gaps in access control, and the phishing risk fell." /></div>
            <ErrorText id="ra-e" text={fieldError} />
            <button className="btn pri" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save assessment'}</button>
          </form>
        </Card>
      )}
    </>
  );
}
