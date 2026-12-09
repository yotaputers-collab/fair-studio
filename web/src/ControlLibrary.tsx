import { FormEvent, useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, createControl, listControls, patchControl } from './api';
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

export default function ControlLibrary({ canEdit, onSessionEnded }: { canEdit: boolean; onSessionEnded: () => void }) {
  const [controls, setControls] = useState<Control[] | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [editing, setEditing] = useState<string | 'new' | null>(null);
  const [form, setForm] = useState<Form>(blank);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');

  const fail = useCallback((e: unknown) => {
    if (e instanceof AuthError) { onSessionEnded(); return ''; }
    return e instanceof ApiError ? e.message : 'Something went wrong. Please try again.';
  }, [onSessionEnded]);
  const load = useCallback(async () => { try { setControls(await listControls(showArchived)); } catch (e) { setMessage(fail(e)); } }, [showArchived, fail]);
  useEffect(() => { void load(); }, [load]);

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
      if (editing === 'new') await createControl(body); else await patchControl(editing!, body);
      setEditing(null); setForm(blank); await load();
    } catch (err) { setErrors({ form: fail(err) }); }
  }

  return (
    <>
      <div className="head"><div><h1>Control library</h1>
        <p className="mu">The controls your organisation has. A control&apos;s status is shared by every scenario, so changing it updates them all the next time they run.</p></div>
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
                    {canEdit && <button className="btn" onClick={() => { setEditing(c.id); setForm(toForm(c)); setErrors({}); }} aria-label={`Edit ${c.code}`}>Edit</button>}
                    {canEdit && <button className="btn" onClick={() => archive(c, !c.archived)} aria-label={`${c.archived ? 'Restore' : 'Archive'} ${c.code}`}>{c.archived ? 'Restore' : 'Archive'}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      {editing && canEdit && (
        <Card>
          <h2>{editing === 'new' ? 'Add a control' : 'Edit control'}</h2>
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
