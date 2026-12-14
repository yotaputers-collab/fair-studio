import { FormEvent, useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, createControl, listControls, listNistControls, listScenarios, patchControl } from './api';
import type { NistControl } from './api';
import type { ScenarioRow } from './types';
import AiSuggestPanel from './AiSuggestPanel';
import { Card, ErrorText } from './components';
import { STATUS_LABEL } from './example';
import { amountText, parseAmount, parsePercent, pctText, pctTrim } from './format';
import type { Control, Status } from './types';

interface Form { code: string; name: string; description: string; status: Status; tef: string; vuln: string; lm: string; coverage: string; cost: string }
const blank: Form = { code: '', name: '', description: '', status: 'not_implemented', tef: '', vuln: '', lm: '', coverage: '', cost: '' };
const STATUSES = Object.keys(STATUS_LABEL) as Status[];
const toForm = (c: Control): Form => ({
  code: c.code, name: c.name, description: c.description, status: c.status, tef: pctText(c.tef_red), vuln: pctText(c.vuln_red), lm: pctText(c.lm_red),
  coverage: c.coverage === null ? '' : pctText(c.coverage), cost: c.cost === null ? '' : amountText(c.cost),
});

interface Props { projectId: string; canEdit: boolean; onSessionEnded: () => void; goProposals?: () => void }

export default function ControlLibrary({ projectId, canEdit, onSessionEnded, goProposals }: Props) {
  const [controls, setControls] = useState<Control[] | null>(null);
  const [nistList, setNistList] = useState<NistControl[]>([]);
  const [scenarios, setScenarios] = useState<ScenarioRow[]>([]);
  const [aiControl, setAiControl] = useState<Control | null>(null);
  const [aiScenario, setAiScenario] = useState('');
  const [showArchived, setShowArchived] = useState(false);
  const [editing, setEditing] = useState<string | 'new' | null>(null);
  const [form, setForm] = useState<Form>(blank);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');

  const fail = useCallback((e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return ''; }
    return e instanceof ApiError ? e.message : 'Something went wrong. Please try again.';
  }, [onSessionEnded]);
  const load = useCallback(async () => {
    try { setControls(await listControls(projectId, showArchived)); } catch (e) { setMessage(fail(e)); }
  }, [projectId, showArchived, fail]);
  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [n, s] = await Promise.all([listNistControls(), listScenarios(projectId)]);
        if (!alive) return;
        setNistList(n); setScenarios(s); setAiScenario((id) => id || (s[0]?.id ?? ''));
      } catch (e) { if (alive) setMessage(fail(e)); }
    })();
    return () => { alive = false; };
  }, [projectId, fail]);

  /** Fill the form from a NIST catalogue entry. The effect is a starting point the person can change. */
  function useNist(id: string) {
    const c = nistList.find((x) => x.id === id);
    if (!c) return;
    setForm({ ...form, code: c.id, name: c.name, description: c.why, tef: pctText(c.tef_red), vuln: pctText(c.vuln_red), lm: pctText(c.lm_red) });
  }

  async function changeStatus(c: Control, status: Status) {
    setMessage('');
    try {
      await patchControl(c.id, { status });
      setMessage(`${c.code} is now “${STATUS_LABEL[status]}”.${c.used_in ? ` This changes the results of ${c.used_in} scenario${c.used_in === 1 ? '' : 's'} the next time they are run.` : ''}`);
    } catch (e) { setMessage(fail(e)); }
    await load();
  }
  async function archive(c: Control, archived: boolean) {
    setMessage('');
    try { await patchControl(c.id, { archived }); } catch (e) { setMessage(fail(e)); }
    await load();
  }

  function parseForm(): { body?: Parameters<typeof createControl>[0]; errors: Record<string, string> } {
    const errs: Record<string, string> = {};
    if (!form.code.trim()) errs.code = 'Give the control a code, for example CTRL-003';
    if (!form.name.trim()) errs.name = 'Give the control a name';
    const pct = (t: string, k: string) => { if (t.trim() === '') return 0; const v = parsePercent(t); if (v === null || v > 1) { errs[k] = 'Enter 0 to 100'; return 0; } return v; };
    const tef = pct(form.tef, 'tef'), vuln = pct(form.vuln, 'vuln'), lm = pct(form.lm, 'lm');
    let coverage: number | null = null;
    if (form.coverage.trim() !== '') { const v = parsePercent(form.coverage); if (v === null || v > 1) errs.coverage = 'Enter 0 to 100, or leave blank'; else coverage = v; }
    let cost: number | null = null;
    if (form.cost.trim() !== '') { const v = parseAmount(form.cost); if (v === null) errs.cost = 'Enter an amount such as 5m, or leave blank'; else cost = v; }
    if (Object.keys(errs).length) return { errors: errs };
    return { errors: errs, body: { code: form.code.trim(), name: form.name.trim(), description: form.description.trim(), status: form.status, tef_red: tef, vuln_red: vuln, lm_red: lm, coverage, cost } };
  }

  async function submit(e: FormEvent) {
    e.preventDefault(); setMessage('');
    const { body, errors: errs } = parseForm();
    setErrors(errs);
    if (!body) return;
    try {
      if (editing === 'new') await createControl({ ...body, project_id: projectId }); else await patchControl(editing!, body);
      setEditing(null); setForm(blank); await load();
    } catch (err) { setErrors({ form: fail(err) }); }
  }

  return (
    <>
      <div className="head"><div><h1>Control library</h1>
        <p className="mu">The controls in this project. A control&apos;s status is shared by every scenario in the project, so changing it updates them all the next time they run.</p></div>
        {canEdit && <button className="btn pri" onClick={() => { setEditing('new'); setForm(blank); setErrors({}); }}>+ Add control</button>}</div>
      {message && <div role="status" className="note">{message}</div>}
      <label className="radio"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> Show archived</label>
      <Card>
        {controls === null ? <p className="mu">Loading…</p> : controls.length === 0 ? <p className="mu">No controls yet.{canEdit ? ' Add the first one with “Add control”.' : ''}</p> : (
          <table>
            <thead><tr><th>Control</th><th>Status</th><th>Fewer attempts</th><th>Fewer successes</th><th>Smaller loss</th><th>Used in</th><th>Actions</th></tr></thead>
            <tbody>
              {controls.map((c) => (
                <tr key={c.id} className={c.archived ? 'dim' : ''}>
                  <td><b>{c.code}</b> {c.name}{c.archived && <span className="pill tag"> Archived</span>}{c.cost !== null && <div className="mu small">Cost {amountText(c.cost)}</div>}</td>
                  <td>{canEdit && !c.archived ? (
                    <select aria-label={`Status of ${c.code}`} value={c.status} onChange={(e) => changeStatus(c, e.target.value as Status)}>
                      {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                    </select>) : STATUS_LABEL[c.status]}</td>
                  <td>{pctTrim(c.tef_red)}</td><td>{pctTrim(c.vuln_red)}</td><td>{pctTrim(c.lm_red)}</td><td>{c.used_in}</td>
                  <td className="actions">
                    {canEdit && <button className="btn" onClick={() => setAiControl(aiControl?.id === c.id ? null : c)} aria-label={`Ask the AI about ${c.code}`}>AI effect</button>}
                    {canEdit && <button className="btn" onClick={() => { setEditing(c.id); setForm(toForm(c)); setErrors({}); }} aria-label={`Edit ${c.code}`}>Edit</button>}
                    {canEdit && <button className="btn" onClick={() => archive(c, !c.archived)} aria-label={`${c.archived ? 'Restore' : 'Archive'} ${c.code}`}>{c.archived ? 'Restore' : 'Archive'}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      {aiControl && canEdit && (
        <>
          <Card>
            <h3>Which scenario should the AI judge {aiControl.code} against?</h3>
            <p className="mu">The AI reads your organisation context, your assets and this scenario, then suggests how much risk the control removes.</p>
            {scenarios.length === 0 ? <p className="mu">No scenarios yet. Create one first.</p> : (
              <div>
                <label htmlFor="ai-scn">Scenario</label>
                <select id="ai-scn" value={aiScenario} onChange={(e) => setAiScenario(e.target.value)}>
                  {scenarios.map((s) => <option key={s.id} value={s.id}>{s.code} {s.name}</option>)}
                </select>
              </div>
            )}
          </Card>
          {aiScenario && (
            <AiSuggestPanel scenarioId={aiScenario} focus="control_effect" controlId={aiControl.id} canEdit={canEdit}
              onSessionEnded={onSessionEnded} goProposals={goProposals}
              title={`Ask the AI for the effect of ${aiControl.code}`}
              intro="The AI suggests how much of the event frequency, the vulnerability and the loss this control removes. A person approves the change before it is used in any scenario."
              button="Suggest the effect" />
          )}
        </>
      )}
      {editing && canEdit && (
        <Card>
          <h2>{editing === 'new' ? 'Add a control' : 'Edit control'}</h2>
          {editing === 'new' && nistList.length > 0 && (
            <div>
              <label htmlFor="c-nist">Start from a NIST control (optional)</label>
              <select id="c-nist" value="" onChange={(e) => useNist(e.target.value)}>
                <option value="">Choose one…</option>
                {nistList.map((c) => <option key={c.id} value={c.id}>{c.id} {c.name}</option>)}
              </select>
              <p className="mu small">The code, name and effect are filled in. Check the effect and change it if your evidence says something else.</p>
            </div>
          )}
          <form onSubmit={submit} aria-label="Control form">
            <div className="triple wide2">
              <div><label htmlFor="c-code">Code</label><input id="c-code" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} /><ErrorText id="c-code-e" text={errors.code} /></div>
              <div><label htmlFor="c-name">Name</label><input id="c-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /><ErrorText id="c-name-e" text={errors.name} /></div>
              <div><label htmlFor="c-status">Status</label>
                <select id="c-status" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value as Status })}>
                  {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}</select></div>
            </div>
            <p className="mu small">Default effect, as a percentage. Each scenario can use its own value instead.</p>
            <div className="triple">
              {([['tef', 'Fewer attempts %'], ['vuln', 'Fewer successes %'], ['lm', 'Smaller loss %']] as const).map(([k, label]) => (
                <div key={k}><label htmlFor={`c-${k}`}>{label}</label><input id={`c-${k}`} inputMode="decimal" value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /><ErrorText id={`c-${k}-e`} text={errors[k]} /></div>
              ))}
            </div>
            <div className="triple">
              <div><label htmlFor="c-cov">Share counted when partly implemented % (optional)</label><input id="c-cov" value={form.coverage} onChange={(e) => setForm({ ...form, coverage: e.target.value })} /><ErrorText id="c-cov-e" text={errors.coverage} /></div>
              <div><label htmlFor="c-cost">Cost ₦ (optional)</label><input id="c-cost" value={form.cost} onChange={(e) => setForm({ ...form, cost: e.target.value })} /><ErrorText id="c-cost-e" text={errors.cost} /></div>
            </div>
            <ErrorText id="c-form-e" text={errors.form} />
            <p className="row"><button className="btn pri" type="submit">Save control</button><button type="button" className="btn" onClick={() => setEditing(null)}>Cancel</button></p>
          </form>
        </Card>
      )}
    </>
  );
}
