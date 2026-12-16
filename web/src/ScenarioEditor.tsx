import { useEffect, useMemo, useState } from 'react';
import { ApiError, AuthError, createControl, createScenario, getRun, getScenario, getSettings, listControls, listRuns, runScenario, saveScenario } from './api';
import AiSuggestPanel from './AiSuggestPanel';
import ControlEffectsStep from './ControlEffectsStep';
import EstimateStep from './EstimateStep';
import HealthStep from './HealthStep';
import RiskSuggestPanel from './RiskSuggestPanel';
import { Card, ErrorText, Results } from './components';
import { EXAMPLE_CONTROLS, EXAMPLE_SCENARIO } from './example';
import { amountText, naira, pctText } from './format';
import type { Control, Dist, FactorKey, OrgSettings, RunRow, SavedRun, ScenarioDetail, Triple } from './types';
import { EditorDraft, FACTORS, LinkDraft, RunOptions, blankDraft, validateDraft, validateRunOptions } from './validation';

const STEPS = ['Scenario', 'Estimate', 'Controls', 'Results', 'Review'];
const DIST_TEXT: Record<Dist, string> = {
  triangular: 'Triangular (recommended): uses your minimum, most likely and maximum values.',
  pert: 'PERT: like triangular, but gives more weight to the most likely value.',
  uniform: 'Uniform: every value between minimum and maximum is equally likely. It ignores "most likely". The original workbook worked this way.',
};
const TEXT = { count: (x: number) => String(x), percent: pctText, amount: amountText };
const kindOf = (k: FactorKey) => FACTORS.find((f) => f.key === k)!.kind;

function draftFrom(d: ScenarioDetail): EditorDraft {
  const t = (k: FactorKey) => d[k].map((v) => TEXT[kindOf(k)](v)) as Triple<string>;
  const o = (x: number | null) => (x === null ? '' : pctText(x));
  return {
    code: d.code, name: d.name, description: d.description, tef: t('tef'), vuln: t('vuln'), primary: t('primary'), secondary: t('secondary'),
    controls: d.controls.map((c) => ({ control_id: c.control_id, tef: o(c.tef_red), vuln: o(c.vuln_red), lm: o(c.lm_red), note: c.note })),
  };
}

export interface EditorProps {
  projectId: string; scenarioId: string | null; canEdit: boolean; roleLabel: string; onBack: () => void; onSessionEnded: () => void;
  goLibrary: () => void; goProposals?: () => void;
}

export default function ScenarioEditor({ projectId, scenarioId, canEdit, roleLabel, onBack, onSessionEnded, goLibrary, goProposals }: EditorProps) {
  const [id, setId] = useState<string | null>(scenarioId);
  const [loading, setLoading] = useState(true);
  const [library, setLibrary] = useState<Control[]>([]);
  const [org, setOrg] = useState<OrgSettings | null>(null);
  const [detail, setDetail] = useState<ScenarioDetail | null>(null);
  const [draft, setDraftRaw] = useState<EditorDraft>(blankDraft);
  const [snapshot, setSnapshot] = useState(JSON.stringify(blankDraft()));
  const [step, setStep] = useState(0);
  const [showErrors, setShowErrors] = useState(false);
  const [opts, setOpts] = useState<RunOptions>({ dist: 'triangular', n: '10000', seed: '', appetite: '' });
  const [result, setResult] = useState<SavedRun | null>(null);
  const [runs, setRuns] = useState<RunRow[]>([]);
  const [busy, setBusy] = useState<'' | 'save' | 'run' | 'example'>('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [leaving, setLeaving] = useState(false);

  const fail = (e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return; }
    setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
  };

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [lib, settings, d, rs] = await Promise.all([
          listControls(projectId), getSettings(), scenarioId ? getScenario(scenarioId) : Promise.resolve(null), scenarioId ? listRuns(scenarioId) : Promise.resolve([] as RunRow[]),
        ]);
        if (!alive) return;
        setLibrary(lib); setOrg(settings); setRuns(rs);
        setOpts({ dist: settings.distribution, n: String(settings.iterations), seed: '', appetite: amountText(settings.appetite_annual) });
        if (d) { const dr = draftFrom(d); setDetail(d); setDraftRaw(dr); setSnapshot(JSON.stringify(dr)); }
      } catch (e) { if (alive) fail(e); }
      finally { if (alive) setLoading(false); }
    })();
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const dirty = JSON.stringify(draft) !== snapshot;
  const v = useMemo(() => validateDraft(draft), [draft]);
  const err = (k: string) => (showErrors ? v.errors[k] : undefined);
  const setDraft = (d: EditorDraft) => { setDraftRaw(d); setResult(null); setMessage(''); };
  const STEP_ERR: ((k: string) => boolean)[] = [
    (k) => k === 'name' || k === 'code',
    (k) => FACTORS.some((f) => k.startsWith(`${f.key}.`)),
    (k) => k.startsWith('controls.'),
    () => false,
    () => false,
  ];
  const stepHasErrors = (s: number) => Object.keys(v.errors).some(STEP_ERR[s]);
  const next = () => { if (stepHasErrors(step)) { setShowErrors(true); return; } setShowErrors(false); setStep(step + 1); };
  const goto = (s: number) => { if (s <= step || !stepHasErrors(step)) { setShowErrors(false); setStep(s); } };

  const setFactor = (k: FactorKey, i: number, val: string) => { const t = [...draft[k]] as Triple<string>; t[i] = val; setDraft({ ...draft, [k]: t }); };
  const setLink = (cid: string, patch: Partial<LinkDraft>) => setDraft({ ...draft, controls: draft.controls.map((l) => (l.control_id === cid ? { ...l, ...patch } : l)) });
  const toggle = (cid: string, on: boolean) => setDraft({
    ...draft, controls: on ? [...draft.controls, { control_id: cid, tef: '', vuln: '', lm: '', note: '' }] : draft.controls.filter((l) => l.control_id !== cid),
  });

  async function save(): Promise<ScenarioDetail | null> {
    setShowErrors(true); setError(''); setMessage('');
    if (!v.payload) return null;
    setBusy('save');
    try {
      const out = id && detail ? await saveScenario(id, { ...v.payload, version: detail.version })
        : await createScenario({ ...v.payload, project_id: projectId });
      const dr = draftFrom(out);
      setId(out.id); setDetail(out); setDraftRaw(dr); setSnapshot(JSON.stringify(dr)); setShowErrors(false);
      setMessage(`Saved as ${out.code}, version ${out.version}.`);
      return out;
    } catch (e) { fail(e); return null; }
    finally { setBusy(''); }
  }

  async function run(sameSeed = false) {
    setShowErrors(true); setError('');
    const o = validateRunOptions(opts);
    if (Object.keys(o.errors).length || !v.payload) return;
    let sid = id;
    if (dirty || !id) { const out = await save(); if (!out) return; sid = out.id; }
    setBusy('run'); setMessage('');
    try {
      const r = await runScenario(sid!, { n: o.n, seed: sameSeed && result ? result.seed : o.seed, dist: opts.dist, appetite: o.appetite });
      setResult(r); setRuns(await listRuns(sid!));
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  function adopt(out: ScenarioDetail) {
    const dr = draftFrom(out);
    setId(out.id); setDetail(out); setDraftRaw(dr); setSnapshot(JSON.stringify(dr)); setShowErrors(false);
    setMessage(`Opened ${out.code}. Check each value, then run the simulation.`);
  }

  async function reload() {
    if (!id) return;
    try {
      const out = await getScenario(id);
      const dr = draftFrom(out);
      setDetail(out); setDraftRaw(dr); setSnapshot(JSON.stringify(dr)); setResult(null); setMessage('');
    } catch (e) { fail(e); }
  }

  async function openRun(runId: string) {
    setError('');
    try { setResult(await getRun(id!, runId)); } catch (e) { fail(e); }
  }

  async function loadExample() {
    setBusy('example'); setError('');
    try {
      const have = new Map(library.map((c) => [c.code, c]));
      const made: Control[] = [];
      for (const ex of EXAMPLE_CONTROLS) {
        if (!have.has(ex.code)) { const c = await createControl({ ...ex, project_id: projectId }); have.set(ex.code, c); made.push(c); }
      }
      if (made.length) setLibrary((l) => [...l, ...made]);
      setDraft({
        ...blankDraft(), ...EXAMPLE_SCENARIO,
        controls: EXAMPLE_CONTROLS.map((ex) => ({ control_id: have.get(ex.code)!.id, tef: '', vuln: '', lm: '', note: '' })),
      });
      setShowErrors(false);
    } catch (e) { fail(e); }
    finally { setBusy(''); }
  }

  function leave() { if (dirty) setLeaving(true); else onBack(); }

  if (loading) return <p className="mu">Loading…</p>;
  const runBlocked = !canEdit ? `Your role (${roleLabel}) cannot run simulations. Ask an organisation admin for the Analyst role.` : '';

  return (
    <>
      <p><button className="btn" onClick={leave}>← All scenarios</button></p>
      {leaving && (
        <div role="alert" className="warn">You have unsaved changes.{' '}
          <button className="btn" onClick={onBack}>Leave without saving</button>{' '}<button className="btn" onClick={() => setLeaving(false)}>Stay</button></div>
      )}
      <h1>{draft.name.trim() || 'New scenario'}{detail && <small className="mu"> {detail.code} · version {detail.version}</small>}</h1>
      <p className="mu">
        {canEdit ? (dirty || !id ? 'Unsaved changes.' : 'All changes saved.') : `You are viewing this scenario. Your role (${roleLabel}) cannot change it.`}
        {message && <span role="status"> {message}</span>}
      </p>
      {error && <div role="alert" className="err block">{error}</div>}
      <nav aria-label="Steps" className="steps">
        {STEPS.map((s, i) => (
          <button key={s} className={`pill${i === step ? ' cur' : i < step ? ' done' : ''}`} aria-current={i === step ? 'step' : undefined}
            disabled={i > step && stepHasErrors(step)} onClick={() => goto(i)}>{i + 1} {s}{i < step ? ' ✓' : ''}</button>
        ))}
      </nav>

      {step === 0 && (
        <RiskSuggestPanel projectId={projectId} canEdit={canEdit} onDrafted={adopt} onSessionEnded={onSessionEnded}
          onUseName={(name) => { setDraft({ ...draft, name }); setMessage('Risk name filled in. Add the numbers in the Estimate step.'); }} />
      )}

      <fieldset className="plain-fs" disabled={!canEdit}>
        {step === 0 && (
          <Card>
            <h2>What could go wrong?</h2>
            <p className="mu">A scenario is one way something could go wrong, such as an attacker stealing staff logins.</p>
            <label htmlFor="sname">Name</label>
            <input id="sname" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="Phishing attack: staff credential theft" aria-describedby="sname-e" />
            <ErrorText id="sname-e" text={err('name')} />
            <label htmlFor="sdesc">Description (optional)</label>
            <input id="sdesc" value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
            {!id && (
              <>
                <label htmlFor="sid">ID (leave blank to number it automatically)</label>
                <input id="sid" value={draft.code} onChange={(e) => setDraft({ ...draft, code: e.target.value })} placeholder="SCN-01" aria-describedby="sid-e" />
                <ErrorText id="sid-e" text={err('code')} />
                <p><button className="btn" disabled={busy !== ''} onClick={loadExample}>Load example: SCN-01 from your workbook</button></p>
              </>
            )}
          </Card>
        )}

        {step === 1 && (
          <EstimateStep scenarioId={id} draft={draft} dirty={dirty} canEdit={canEdit} roleLabel={roleLabel}
            origin={detail?.origin ?? {}} err={err} setFactor={setFactor} warnings={v.warnings}
            onReload={reload} onSessionEnded={onSessionEnded} goProposals={goProposals} />
        )}

        {step === 2 && (
          <>
            {id && (
              <Card>
                <AiSuggestPanel scenarioId={id} focus="controls" canEdit={canEdit} onSessionEnded={onSessionEnded} goProposals={goProposals}
                  title="Ask the AI for controls"
                  intro="The AI picks NIST SP 800-53 controls that fit this scenario and your organisation, and suggests how much risk each one removes. A person approves each control before it joins your library."
                  button="Suggest NIST controls" />
              </Card>
            )}
            <ControlEffectsStep scenarioId={id} draft={draft} dirty={dirty} canEdit={canEdit} roleLabel={roleLabel}
              library={library} partialCoverage={org?.partial_coverage ?? 0.5} err={err}
              onSetLink={setLink} onToggle={toggle} onReload={reload} onSessionEnded={onSessionEnded}
              goLibrary={goLibrary} goProposals={goProposals} />
          </>
        )}
      </fieldset>

      {step === 3 && (
        <>
          <Card>
            <h2>Run the simulation</h2>
            <p className="mu">Running saves your changes first, then keeps the result with the exact numbers used, so it can be reproduced later.</p>
            <fieldset className="dist" disabled={!canEdit}><legend>How the three numbers are used</legend>
              {(Object.keys(DIST_TEXT) as Dist[]).map((d) => (
                <label key={d} className="radio"><input type="radio" name="dist" checked={opts.dist === d} onChange={() => { setOpts({ ...opts, dist: d }); setResult(null); }} /> {DIST_TEXT[d]}</label>
              ))}
            </fieldset>
            <div className="triple">
              {([['n', 'Simulated years', 'settings.n'], ['appetite', 'Risk appetite (₦ a year)', 'settings.appetite'], ['seed', 'Seed (optional)', 'settings.seed']] as const).map(([k, label, ek]) => (
                <div key={k}><label htmlFor={`run-${k}`}>{label}</label>
                  <input id={`run-${k}`} disabled={!canEdit} value={opts[k]} onChange={(e) => setOpts({ ...opts, [k]: e.target.value })} aria-describedby={`run-${k}-e`} />
                  <ErrorText id={`run-${k}-e`} text={showErrors ? validateRunOptions(opts).errors[ek] : undefined} /></div>
              ))}
            </div>
            <p className="mu small">Use the same seed to get exactly the same result again. Leave it blank for a fresh run.</p>
            {stepHasErrors(0) || stepHasErrors(1) || stepHasErrors(2) ? <div className="warn">Some earlier answers need fixing before this can run. Go back and check the highlighted fields.</div> : null}
            <button className="btn pri" onClick={() => run()} disabled={busy !== '' || !canEdit}>{busy === 'run' ? 'Running…' : busy === 'save' ? 'Saving…' : 'Run simulation'}</button>
            {runBlocked && <p className="warn">{runBlocked}</p>}
          </Card>
          {result && (
            <>
              {result.scenario.version !== (detail?.version ?? result.scenario.version) && (
                <div className="warn">This result used version {result.scenario.version}. The scenario is now version {detail?.version}.</div>
              )}
              <Results res={result} onRerun={() => run(true)} />
            </>
          )}
          {runs.length > 0 && (
            <Card>
              <h3>Earlier runs</h3>
              <table>
                <thead><tr><th>When</th><th>Version</th><th>Average a year</th><th>By</th><th /></tr></thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.run_id}>
                      <td>{new Date(r.created_at).toLocaleString()}</td><td>{r.version}</td>
                      <td>{r.current ? naira(r.current.mean) : ''}</td><td>{r.run_by}</td>
                      <td><button className="btn" onClick={() => openRun(r.run_id)} aria-label={`View run from ${r.created_at}`}>View</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </>
      )}

        {step === 4 && (
          <HealthStep scenarioId={id} version={detail?.version} status={detail?.status ?? 'draft'} canEdit={canEdit} roleLabel={roleLabel}
            dirty={dirty} result={result} onSave={save} onReload={reload} onSessionEnded={onSessionEnded}
            goLibrary={goLibrary} goStep={goto} />
        )}

      <div className="foot">
        <button className="btn" onClick={() => (step === 0 ? leave() : goto(step - 1))}>Back</button>
        <span className="row">
          {canEdit && step < 4 && <button className="btn" onClick={() => save()} disabled={busy !== '' || (!dirty && !!id)}>{busy === 'save' ? 'Saving…' : 'Save'}</button>}
          {step < 4 && <button className="btn pri" onClick={next}>Next</button>}
        </span>
      </div>
    </>
  );
}
