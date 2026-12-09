import { FormEvent, useEffect, useState } from 'react';
import { ApiError, AuthError, getSettings, putSettings } from './api';
import { Card, ErrorText } from './components';
import { amountText, parseAmount, parseNumber, parsePercent, pctText } from './format';
import type { Dist, OrgSettings } from './types';

export default function SettingsPage({ onSessionEnded }: { onSessionEnded: () => void }) {
  const [s, setS] = useState<OrgSettings | null>(null);
  const [f, setF] = useState({ appetite: '', medium: '', high: '', critical: '', iterations: '', partial: '', dist: 'triangular' as Dist, drafts: true });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');

  const fill = (x: OrgSettings) => setF({ appetite: amountText(x.appetite_annual), medium: amountText(x.level_medium), high: amountText(x.level_high), critical: amountText(x.level_critical),
    iterations: String(x.iterations), partial: pctText(x.partial_coverage), dist: x.distribution, drafts: x.include_drafts });
  useEffect(() => {
    getSettings().then((x) => { setS(x); fill(x); }).catch((e) => { if (e instanceof AuthError) onSessionEnded(); else setMessage(e instanceof ApiError ? e.message : 'Something went wrong.'); });
  }, [onSessionEnded]);

  async function submit(e: FormEvent) {
    e.preventDefault(); setMessage('');
    const errs: Record<string, string> = {};
    const amt = (t: string, k: string) => { const v = parseAmount(t); if (v === null) errs[k] = 'Enter an amount such as 50m'; return v ?? 0; };
    const appetite = amt(f.appetite, 'appetite'), medium = amt(f.medium, 'medium'), high = amt(f.high, 'high'), critical = amt(f.critical, 'critical');
    const it = parseNumber(f.iterations);
    if (it === null || !Number.isInteger(it) || it < 100 || it > 200000) errs.iterations = 'Use a whole number from 100 to 200,000';
    const partial = parsePercent(f.partial);
    if (partial === null || partial > 1) errs.partial = 'Enter 0 to 100';
    if (!errs.medium && !errs.high && !errs.critical && !(medium <= high && high <= critical)) errs.critical = 'Levels must rise: Medium, then High, then Critical';
    setErrors(errs);
    if (Object.keys(errs).length || !s) return;
    try {
      const out = await putSettings({ ...s, appetite_annual: appetite, level_medium: medium, level_high: high, level_critical: critical, iterations: it!, partial_coverage: partial!, distribution: f.dist, include_drafts: f.drafts });
      setS(out); fill(out); setMessage('Settings saved. They apply the next time results are calculated.');
    } catch (err) {
      if (err instanceof AuthError) onSessionEnded(); else setErrors({ form: err instanceof ApiError ? err.message : 'Something went wrong. Please try again.' });
    }
  }
  const field = (id: string, label: string, key: 'appetite' | 'medium' | 'high' | 'critical' | 'iterations' | 'partial', help?: string) => (
    <div><label htmlFor={id}>{label}</label><input id={id} value={f[key]} onChange={(e) => setF({ ...f, [key]: e.target.value })} aria-describedby={`${id}-e`} />
      {help && <div className="mu small">{help}</div>}<ErrorText id={`${id}-e`} text={errors[key]} /></div>
  );

  return (
    <>
      <h1>Settings</h1>
      <p className="mu">How this organisation measures risk. Only admins can change these.</p>
      {message && <div role="status" className="note">{message}</div>}
      {!s ? <p className="mu">Loading…</p> : (
        <form onSubmit={submit} aria-label="Organisation settings">
          <Card>
            <h2>Risk appetite and levels</h2>
            <div className="triple wide2">{field('st-app', 'Annual risk appetite (₦)', 'appetite', 'The most loss a year that leadership accepts.')}</div>
            <p className="mu small">A scenario&apos;s average yearly loss is named by these thresholds:</p>
            <div className="triple">
              {field('st-med', 'Medium above (₦)', 'medium')}{field('st-high', 'High above (₦)', 'high')}{field('st-crit', 'Critical above (₦)', 'critical')}
            </div>
          </Card>
          <Card>
            <h2>Simulation defaults</h2>
            <div className="triple">
              {field('st-it', 'Simulated years', 'iterations')}
              <div><label htmlFor="st-dist">How the three numbers are used</label>
                <select id="st-dist" value={f.dist} onChange={(e) => setF({ ...f, dist: e.target.value as Dist })}>
                  <option value="triangular">Triangular (recommended)</option><option value="pert">PERT</option><option value="uniform">Uniform (ignores “most likely”)</option></select></div>
              {field('st-part', 'Share counted when a control is partly implemented (%)', 'partial')}
            </div>
            <label className="radio"><input type="checkbox" checked={f.drafts} onChange={(e) => setF({ ...f, drafts: e.target.checked })} /> Count draft scenarios in dashboard totals (approval comes in a later stage, so until then drafts are counted)</label>
          </Card>
          <ErrorText id="st-form-e" text={errors.form} />
          <button className="btn pri" type="submit">Save settings</button>
        </form>
      )}
    </>
  );
}
