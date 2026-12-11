import { useEffect, useState } from 'react';
import { ApiError, AuthError, createImport, getImport, listImports, runImport, saveImportStep, suggestRisks } from './api';
import { Card } from './components';
import { naira } from './format';
import type { ImportJob, ImportJobRow, ImportReport } from './types';

interface Props { onSessionEnded: () => void; goScenarios: () => void }

const STEPS = ['Your file', 'What we found', 'Settings', 'Controls', 'Scenarios', 'Import'];
const STATUS_TEXT = { ok: 'OK', check: 'Check', skipped: 'Skipped', created: 'Created' } as const;
const STATUS_CLASS = { ok: 'hf-ok', check: 'hf-warn', skipped: 'tag', created: 'hf-ok' } as const;

function readBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('The file could not be read.'));
    reader.onload = () => {
      const text = String(reader.result ?? '');
      resolve(text.slice(text.indexOf(',') + 1));
    };
    reader.readAsDataURL(file);
  });
}

/** Screen 7: the six-step setup. A preview is saved, so the person can close the page and come back. */
export default function SetupImportPage({ onSessionEnded, goScenarios }: Props) {
  const [history, setHistory] = useState<ImportJobRow[]>([]);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [step, setStep] = useState(1);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<'' | 'upload' | 'step' | 'import' | 'fresh'>('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const fail = (e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  };

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const rows = await listImports();
        if (!alive) return;
        setHistory(rows);
        const open = rows.find((r) => r.status === 'preview');
        if (open) {
          const j = await getImport(open.id);
          if (alive) { setJob(j); setStep(j.step); }
        }
      } catch (e) { if (alive) fail(e); }
    })();
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function upload() {
    if (!file) return;
    setError(''); setMessage(''); setBusy('upload');
    try {
      const j = await createImport(file.name, await readBase64(file));
      setJob(j); setStep(2);
      await saveImportStep(j.id, 2);
      setMessage(`Read ${j.filename}. Nothing is saved until you press “Import and continue”.`);
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  async function goTo(n: number) {
    if (!job) return;
    setStep(n);
    if (job.status === 'preview') {
      try { await saveImportStep(job.id, n); setHistory(await listImports()); } catch (e) { fail(e); }
    }
  }

  async function doImport() {
    if (!job) return;
    setError(''); setMessage(''); setBusy('import');
    try {
      const done = await runImport(job.id);
      setJob(done); setStep(6);
      setHistory(await listImports());
      setMessage('Import finished. Read the report below.');
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  async function startFresh() {
    setError(''); setMessage(''); setBusy('fresh');
    try {
      const out = await suggestRisks();
      setMessage(out.candidates.length > 0
        ? `The AI proposed ${out.candidates.length} risk${out.candidates.length === 1 ? '' : 's'}. Open Scenarios and draft the ones you want.`
        : 'The AI proposed no risk. Add your context and assets first, then try again.');
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  function reset() { setJob(null); setStep(1); setFile(null); setMessage(''); }

  const p = job?.preview;
  const report = job?.status === 'imported' ? (job.report as ImportReport) : null;

  return (
    <>
      <div className="head"><div><h1>Setup &amp; import</h1>
        <p className="mu">Bring in your workbook. You see what was found before anything changes. Your place is saved at every step.</p></div>
        {job && <button className="btn" onClick={reset}>Start another import</button>}</div>
      {error && <div role="alert" className="err block">{error}</div>}
      {message && <p role="status" className="note">{message}</p>}

      <nav aria-label="Setup steps" className="steps">
        {STEPS.map((s, i) => (
          <button key={s} className={`pill${i + 1 === step ? ' cur' : i + 1 < step ? ' done' : ''}`}
            aria-current={i + 1 === step ? 'step' : undefined}
            disabled={!job && i + 1 > 1} onClick={() => void goTo(i + 1)}>{i + 1} {s}{i + 1 < step ? ' ✓' : ''}</button>
        ))}
      </nav>

      {step === 1 && (
        <>
          <Card>
            <h3>Choose your workbook</h3>
            <p className="mu">An .xlsx file with an Executive_Dashboard, a Risk_Register, optional SCN_01 to SCN_04 sheets, and a Control_Library.</p>
            <label htmlFor="wb">Workbook (.xlsx)</label>
            <input id="wb" type="file" accept=".xlsx,.xlsm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <p className="row wrap">
              <button className="btn pri" onClick={() => void upload()} disabled={!file || busy !== ''}>
                {busy === 'upload' ? 'Reading…' : 'Upload and check'}
              </button>
            </p>
            <p className="mu small">The page keeps the file name and the preview, not the file itself. You can come back to it later.</p>
          </Card>
          <Card>
            <h3>Download template</h3>
            <p className="mu">Download a sample .xlsx file to see the expected format.</p>
            <a className="btn" href="./template.xlsx" download>Download Excel template</a>
          </Card>
          <Card>
            <h3>Start fresh</h3>
            <p className="mu">No workbook? Ask the AI for risks that fit your sector and the assets you listed. You draft each one yourself.</p>
            <div className="row wrap">
              <button className="btn" onClick={() => void startFresh()} disabled={busy !== ''}>
                {busy === 'fresh' ? 'The AI is working…' : 'Ask the AI for sector-typical risks'}
              </button>
              <button className="btn" onClick={goScenarios}>Open Scenarios</button>
            </div>
            <p className="mu small">This needs a model key. An admin can set one on the AI settings page.</p>
          </Card>
        </>
      )}

      {job && p && step === 2 && (
        <Card>
          <h3>What we found</h3>
          <p className="mu">{job.filename} · {p.counts.controls} control(s), {p.counts.scenarios} scenario(s), {p.counts.ready} ready to import, {p.counts.checks} thing(s) to check.</p>
          <table>
            <thead><tr><th>Sheet</th><th>Rows</th><th>Becomes</th></tr></thead>
            <tbody>
              {p.sheets.map((s) => (
                <tr key={s.name}><td>{s.name}</td><td>{s.rows}</td>
                  <td className="mu">{/control/i.test(s.name) ? 'Controls' : /register|dashboard|scn/i.test(s.name) ? 'Settings and scenarios' : 'Not used'}</td></tr>
              ))}
            </tbody>
          </table>
          {p.tidy.length > 0 && <div className="warn">{p.tidy.map((t) => <p key={t}>{t}</p>)}</div>}
          <table>
            <thead><tr><th>Sheet</th><th>Row</th><th>Type</th><th>Status</th><th>What happens</th></tr></thead>
            <tbody>
              {p.rows.map((r, i) => (
                <tr key={i}>
                  <td>{r.sheet}</td><td>{r.row_no ?? '—'}</td><td>{r.kind}</td>
                  <td><span className={`pill ${STATUS_CLASS[r.status]}`}>{STATUS_TEXT[r.status]}</span></td>
                  <td className="mu small">{r.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {job && p && step === 3 && (
        <Card>
          <h3>Organisation settings</h3>
          {Object.keys(p.settings).length === 0 ? <p className="mu">No settings were found. Your current settings stay as they are.</p> : (
            <table>
              <tbody>
                {Object.entries(p.settings).map(([k, v]) => (
                  <tr key={k}><th>{k === 'appetite_annual' ? 'Risk appetite a year' : k === 'iterations' ? 'Simulated years' : k}</th>
                    <td>{k === 'appetite_annual' ? naira(Number(v)) : String(v)}</td></tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="mu small">These values apply when you import. You can change them later on the Settings page.</p>
        </Card>
      )}

      {job && p && step === 4 && (
        <Card>
          <h3>Controls ({p.controls.length})</h3>
          {p.controls.length === 0 ? <p className="mu">No controls were found.</p> : (
            <table>
              <thead><tr><th>Code</th><th>Name</th><th>Status</th><th>Fewer attempts</th><th>Fewer successes</th><th>Smaller loss</th></tr></thead>
              <tbody>
                {p.controls.map((c) => (
                  <tr key={c.code}><td><b>{c.code}</b></td><td>{c.name}</td><td>{c.status.replace('_', ' ')}</td>
                    <td>{Math.round(c.tef_red * 100)}%</td><td>{Math.round(c.vuln_red * 100)}%</td><td>{Math.round(c.lm_red * 100)}%</td></tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}

      {job && p && step === 5 && (
        <Card>
          <h3>Scenarios ({p.scenarios.length})</h3>
          {p.scenarios.length === 0 ? <p className="mu">No scenarios were found.</p> : (
            <table>
              <thead><tr><th>Code</th><th>Name</th><th>Ranges</th><th>Status</th></tr></thead>
              <tbody>
                {p.scenarios.map((s) => (
                  <tr key={`${s.source}-${s.code}-${s.name}`}>
                    <td>{s.code || 'Auto'}</td><td>{s.name}</td>
                    <td className="mu small">{(['tef', 'vuln', 'primary', 'secondary'] as const)
                      .map((k) => (s.ranges[k] ? `${k}: ${s.ranges[k]!.join(' / ')}` : `${k}: missing`)).join(' · ')}</td>
                    <td>{Object.keys(s.ranges).length === 4
                      ? <span className="pill hf-ok">Ready</span>
                      : <span className="pill hf-warn">Needs a range</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="mu small">A scenario without all four ranges is skipped on import and listed in the report.</p>
        </Card>
      )}

      {job && step === 6 && (
        <Card>
          <h3>{job.status === 'imported' ? 'Import report' : 'Ready to import?'}</h3>
          {job.status !== 'imported' ? (
            <>
              <p>The import adds {p?.counts.controls ?? 0} control(s), {p?.counts.scenarios ?? 0} scenario(s) and the settings above.
                Rows marked “Check” may be skipped. This runs as one transaction: if something fails, nothing is kept.</p>
              <button className="btn pri" onClick={() => void doImport()} disabled={busy !== ''}>
                {busy === 'import' ? 'Importing…' : 'Import and continue'}
              </button>
            </>
          ) : report ? (
            <>
              <div className="kpis">
                <Card><div className="mu">Controls added</div><b className="big">{report.controls_created}</b></Card>
                <Card><div className="mu">Controls skipped</div><b className="big">{report.controls_skipped}</b></Card>
                <Card><div className="mu">Scenarios added</div><b className="big">{report.scenarios_created}</b></Card>
                <Card><div className="mu">Scenarios skipped</div><b className="big">{report.scenarios_skipped}</b></Card>
              </div>
              {report.items.length > 0 && (
                <table>
                  <thead><tr><th>Type</th><th>Name</th><th>Status</th><th>Why</th></tr></thead>
                  <tbody>
                    {report.items.map((it, i) => (
                      <tr key={i}><td>{it.kind}</td><td>{it.name}</td>
                        <td>{it.status}</td><td className="mu small">{it.message}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
              <p className="row wrap">
                <button className="btn pri" onClick={goScenarios}>Open scenarios</button>
              </p>
            </>
          ) : null}
        </Card>
      )}

      {history.length > 1 && step === 1 && (
        <Card>
          <h3>Earlier imports</h3>
          <table>
            <thead><tr><th>File</th><th>When</th><th>Status</th><th>Step</th><th /></tr></thead>
            <tbody>
              {history.slice(0, 5).map((h) => (
                <tr key={h.id}><td>{h.filename}</td><td>{new Date(h.created_at).toLocaleString()}</td>
                  <td>{h.status}</td><td>{h.step}</td>
                  <td><button className="btn" onClick={() => { void (async () => { try { const j = await getImport(h.id); setJob(j); setStep(j.step); } catch (e) { fail(e); } })(); }}>Open</button></td></tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {job && job.status === 'preview' && (
        <div className="foot">
          <button className="btn" onClick={() => void goTo(Math.max(1, step - 1))} disabled={step === 1}>Back</button>
          <span className="row">
            <button className="btn pri" onClick={() => void goTo(Math.min(6, step + 1))} disabled={step === 6 || busy !== ''}>Next</button>
          </span>
        </div>
      )}
    </>
  );
}
