import { useMemo, useState } from 'react';
import { ApiError, simulate } from './api';
import { Card, ErrorText, RangeShape, Results } from './components';
import { reductionsFor } from './controls';
import { blankControl, blankScenario, defaultSettings, exampleScenario } from './example';
import { parseAmount, parseNumber, parsePercent, pctTrim } from './format';
import { buildRequest, FACTORS, validateScenario, validateSettings } from './validation';
import type { ControlDraft, Dist, FactorKey, ScenarioDraft, Settings, SimulateResponse, Status, Triple } from './types';

const STEPS = ['Scenario', 'Estimate', 'Controls', 'Results'];
const NAV = ['Dashboard', 'Context & assets', 'Scenarios', 'Risk register', 'Control library', 'Evidence library', 'Agent workspace', 'Reports', 'Org & users', 'Help & guides'];
const STEP_KEYS: ((k: string) => boolean)[] = [
  (k) => k === 'id' || k === 'name',
  (k) => FACTORS.some((f) => k.startsWith(`${f.key}.`)),
  (k) => k.startsWith('controls.') || k === 'settings.partialPct',
  () => false,
];
const UNIT: Record<FactorKey, string> = { tef: 'times a year', vuln: '%', primary: '₦', secondary: '₦' };
const HELP: Record<FactorKey, string> = {
  tef: 'How many times a year this could happen.',
  vuln: 'How likely each attempt is to succeed.',
  primary: 'Direct cost each time it succeeds, for example fraud losses and response.',
  secondary: 'Knock-on cost each time, for example fines, customer loss and legal costs.',
};
const DIST_TEXT: Record<Dist, string> = {
  triangular: 'Triangular (recommended): uses your minimum, most likely and maximum values.',
  pert: 'PERT: like triangular, but gives more weight to the most likely value.',
  uniform: 'Uniform: every value between minimum and maximum is equally likely. It ignores "most likely". The original workbook worked this way.',
};

export default function App() {
  const [step, setStep] = useState(0);
  const [draft, setDraftRaw] = useState<ScenarioDraft>(blankScenario);
  const [settings, setSettingsRaw] = useState<Settings>(defaultSettings);
  const [showErrors, setShowErrors] = useState(false);
  const [result, setResult] = useState<SimulateResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState('');

  const setDraft = (d: ScenarioDraft) => { setDraftRaw(d); setResult(null); };
  const setSettings = (s: Settings) => { setSettingsRaw(s); setResult(null); };
  const v = useMemo(() => validateScenario(draft, settings.partialPct), [draft, settings.partialPct]);
  const err = (k: string) => (showErrors ? v.errors[k] : undefined);
  const stepHasErrors = (s: number) => Object.keys(v.errors).some(STEP_KEYS[s]);

  function next() {
    if (stepHasErrors(step)) { setShowErrors(true); return; }
    setShowErrors(false); setStep(step + 1);
  }
  function goto(s: number) { if (s <= step) { setShowErrors(false); setStep(s); } }

  async function run(reuseSeed = false) {
    setShowErrors(true); setRunError('');
    const sv = validateSettings(settings);
    if (!v.scenario || Object.keys(sv.errors).length) return;
    const s = reuseSeed && result ? { ...settings, seed: String(result.seed) } : settings;
    const { request, errors } = buildRequest(v.scenario, s);
    if (!request || Object.keys(errors).length) return;
    setRunning(true);
    try { setResult(await simulate(request)); }
    catch (e) { setRunError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.'); }
    finally { setRunning(false); }
  }

  const setFactor = (k: FactorKey, i: number, val: string) => {
    const t = [...draft[k]] as Triple<string>; t[i] = val; setDraft({ ...draft, [k]: t });
  };
  const setControl = (i: number, patch: Partial<ControlDraft>) =>
    setDraft({ ...draft, controls: draft.controls.map((c, j) => (j === i ? { ...c, ...patch } : c)) });

  return (
    <div className="app">
      <aside className="sb" aria-label="Main menu">
        <div className="logo">FAIR Studio</div>
        <div className="org"><small>Organisation</small><b>[Your organisation]</b></div>
        {NAV.map((n) => (
          <div key={n} className={`nv${n === 'Scenarios' ? ' on' : ''}`} aria-disabled={n !== 'Scenarios'} title={n === 'Scenarios' ? '' : 'Coming soon'}>{n}</div>
        ))}
      </aside>
      <main>
        <h1>{draft.name.trim() || 'New scenario'}</h1>
        <p className="mu">Slice 1: build a scenario and run the simulation. Saving, login and AI suggestions come next.</p>
        <nav aria-label="Steps" className="steps">
          {STEPS.map((s, i) => (
            <button key={s} className={`pill${i === step ? ' cur' : i < step ? ' done' : ''}`} aria-current={i === step ? 'step' : undefined}
              disabled={i > step} onClick={() => goto(i)}>{i + 1} {s}{i < step ? ' ✓' : ''}</button>
          ))}
        </nav>

        {step === 0 && (
          <Card>
            <h2>What could go wrong?</h2>
            <p className="mu">A scenario is one way something could go wrong, such as an attacker stealing staff logins.</p>
            <label htmlFor="sid">Scenario ID</label>
            <input id="sid" value={draft.id} onChange={(e) => setDraft({ ...draft, id: e.target.value })} placeholder="SCN-01" aria-describedby="sid-e" />
            <ErrorText id="sid-e" text={err('id')} />
            <label htmlFor="sname">Name</label>
            <input id="sname" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="Phishing attack: staff credential theft" aria-describedby="sname-e" />
            <ErrorText id="sname-e" text={err('name')} />
            <p><button className="btn" onClick={() => { setDraft(exampleScenario()); setShowErrors(false); }}>Load example: SCN-01 from your workbook</button></p>
          </Card>
        )}

        {step === 1 && (
          <Card>
            <h2>How big, how often?</h2>
            <p className="mu">For each item give a low, a most likely and a high value. Best guesses are fine; better evidence comes later.</p>
            {FACTORS.map((f) => {
              const parse = f.kind === 'count' ? parseNumber : f.kind === 'percent' ? parsePercent : parseAmount;
              const nums = draft[f.key].map(parse) as Triple<number | null>;
              return (
                <fieldset key={f.key} className="factor">
                  <legend>{f.label} <small className="mu">({UNIT[f.key]})</small></legend>
                  <div className="mu small">{HELP[f.key]}</div>
                  <div className="triple">
                    {['Minimum', 'Most likely', 'Maximum'].map((c, i) => (
                      <div key={c}>
                        <label htmlFor={`${f.key}-${i}`}>{c}</label>
                        <input id={`${f.key}-${i}`} inputMode="decimal" value={draft[f.key][i]} onChange={(e) => setFactor(f.key, i, e.target.value)}
                          aria-invalid={!!err(`${f.key}.${i}`)} aria-describedby={`${f.key}-${i}-e`} />
                        <ErrorText id={`${f.key}-${i}-e`} text={err(`${f.key}.${i}`)} />
                      </div>
                    ))}
                    <RangeShape values={nums} dist={settings.dist} />
                  </div>
                </fieldset>
              );
            })}
            {v.warnings.map((w) => <div key={w} className="warn">{w}</div>)}
          </Card>
        )}

        {step === 2 && (
          <Card>
            <h2>What protects you today?</h2>
            <p className="mu">List the controls that reduce this risk. Enter how much each one reduces (0 to 100%).</p>
            {draft.controls.length === 0 && <p className="mu">No controls yet. You can run without them, or add some.</p>}
            {draft.controls.map((c, i) => (
              <fieldset key={c.key} className="ctl">
                <div className="triple wide">
                  <div><label htmlFor={`c${i}n`}>Control name</label>
                    <input id={`c${i}n`} value={c.name} onChange={(e) => setControl(i, { name: e.target.value })} aria-describedby={`c${i}n-e`} />
                    <ErrorText id={`c${i}n-e`} text={err(`controls.${i}.name`)} /></div>
                  <div><label htmlFor={`c${i}s`}>Status</label>
                    <select id={`c${i}s`} value={c.status} onChange={(e) => setControl(i, { status: e.target.value as Status })}>
                      <option value="implemented">Implemented</option><option value="partial">Partly implemented</option><option value="not_implemented">Not implemented</option>
                    </select></div>
                  {(['tef', 'vuln', 'lm'] as const).map((k) => (
                    <div key={k}><label htmlFor={`c${i}${k}`}>{k === 'tef' ? 'Fewer attempts %' : k === 'vuln' ? 'Fewer successes %' : 'Smaller loss %'}</label>
                      <input id={`c${i}${k}`} inputMode="decimal" value={c[k]} onChange={(e) => setControl(i, { [k]: e.target.value })} aria-describedby={`c${i}${k}-e`} />
                      <ErrorText id={`c${i}${k}-e`} text={err(`controls.${i}.${k}`)} /></div>
                  ))}
                  <button className="btn" onClick={() => setDraft({ ...draft, controls: draft.controls.filter((_, j) => j !== i) })} aria-label={`Remove control ${i + 1}`}>Remove</button>
                </div>
              </fieldset>
            ))}
            <p><button className="btn" onClick={() => setDraft({ ...draft, controls: [...draft.controls, blankControl()] })}>+ Add control</button></p>
            {draft.controls.some((c) => c.status === 'partial') && (
              <div><label htmlFor="pp">A partly implemented control counts for this share (%)</label>
                <input id="pp" value={settings.partialPct} onChange={(e) => setSettings({ ...settings, partialPct: e.target.value })} aria-describedby="pp-e" />
                <ErrorText id="pp-e" text={err('settings.partialPct')} /></div>
            )}
            {v.scenario && v.scenario.controls.length > 0 && (() => {
              const cur = reductionsFor(v.scenario.controls, 'current'), all = reductionsFor(v.scenario.controls, 'proposed');
              return (
                <div className="note"><b>Combined effect.</b> Today: fewer attempts {pctTrim(cur.tef)}, fewer successes {pctTrim(cur.vuln)}, smaller loss {pctTrim(cur.lm)}.
                  With every control fully in place: {pctTrim(all.tef)}, {pctTrim(all.vuln)}, {pctTrim(all.lm)}.</div>
              );
            })()}
          </Card>
        )}

        {step === 3 && (
          <>
            <Card>
              <h2>Run the simulation</h2>
              <fieldset className="dist"><legend>How the three numbers are used</legend>
                {(Object.keys(DIST_TEXT) as Dist[]).map((d) => (
                  <label key={d} className="radio"><input type="radio" name="dist" checked={settings.dist === d} onChange={() => setSettings({ ...settings, dist: d })} /> {DIST_TEXT[d]}</label>
                ))}
              </fieldset>
              <div className="triple">
                <div><label htmlFor="n">Simulated years</label><input id="n" value={settings.n} onChange={(e) => setSettings({ ...settings, n: e.target.value })} aria-describedby="n-e" />
                  <ErrorText id="n-e" text={showErrors ? validateSettings(settings).errors['settings.n'] : undefined} /></div>
                <div><label htmlFor="ap">Risk appetite (₦ a year)</label><input id="ap" value={settings.appetite} onChange={(e) => setSettings({ ...settings, appetite: e.target.value })} aria-describedby="ap-e" />
                  <ErrorText id="ap-e" text={showErrors ? validateSettings(settings).errors['settings.appetite'] : undefined} /></div>
                <div><label htmlFor="seed">Seed (optional)</label><input id="seed" value={settings.seed} onChange={(e) => setSettings({ ...settings, seed: e.target.value })} aria-describedby="seed-e" />
                  <ErrorText id="seed-e" text={showErrors ? validateSettings(settings).errors['settings.seed'] : undefined} /></div>
              </div>
              <p className="mu small">Use the same seed to get exactly the same result again. Leave it blank for a fresh run.</p>
              <button className="btn pri" onClick={() => run()} disabled={running}>{running ? 'Running…' : 'Run simulation'}</button>
              {runError && <div role="alert" className="err block">{runError}</div>}
            </Card>
            {result && <Results res={result} onRerun={() => run(true)} />}
          </>
        )}

        <div className="foot">
          <button className="btn" onClick={() => goto(step - 1)} disabled={step === 0}>Back</button>
          {step < 3 && <button className="btn pri" onClick={next}>Next</button>}
        </div>
      </main>
    </div>
  );
}
