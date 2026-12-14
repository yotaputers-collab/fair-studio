import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, getDashboard } from './api';
import { Card, ExceedanceChart, LevelPill } from './components';
import { naira, pct } from './format';
import type { Dashboard as Dash } from './types';

interface Props {
  projectId: string; canEdit: boolean; onOpen: (id: string) => void; goScenarios: () => void; goLibrary: () => void; onNew: () => void;
  onSessionEnded: () => void;
}
export default function Dashboard({ projectId, canEdit, onOpen, goScenarios, goLibrary, onNew, onSessionEnded }: Props) {
  const [d, setD] = useState<Dash | null>(null);
  const [drafts, setDrafts] = useState<boolean | undefined>(undefined);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try { setD(await getDashboard(projectId, drafts)); setError(''); }
    catch (e) { if (e instanceof AuthError) onSessionEnded(); else setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.'); }
  }, [projectId, drafts, onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  if (error) return <div role="alert" className="err block">{error}</div>;
  if (!d) return <p className="mu">Loading…</p>;

  const p = d.portfolio;

  return (
    < >
      <div className="head"><div><h1>Dashboard</h1>
        <p className="mu">Every scenario in this project, added together.</p></div>
        <div className="row wrap">
          <label className="radio"><input type="checkbox" checked={d.include_drafts} onChange={(e) => setDrafts(e.target.checked)} /> Include draft scenarios</label>
          {canEdit && <button className="btn pri" onClick={onNew}>+ New scenario</button>}
        </div></div>
      {!p ? (
        <Card>
          <h2>{d.excluded > 0 ? 'No approved scenarios yet' : 'Nothing to show yet'}</h2>
          <p className="mu">{d.excluded > 0 ? `${d.excluded} draft scenario${d.excluded === 1 ? ' is' : 's are'} not counted. Tick "Include draft scenarios" to see them.`           : 'Start by adding this project\u2019s controls, then create its first scenario.'}</p>
          <p className="row"><button className="btn" onClick={goLibrary}>Control library</button>
            <button className="btn pri" onClick={goScenarios}>{canEdit ? 'Create a scenario' : 'View scenarios'}</button></p>
        </Card>
      ) : (
        <>
          <div className="kpis">
            <Card><div className="mu">Expected loss a year <Hint text="The average loss across all the simulated years, with your controls in place." /></div><b className="big">{naira(p.residual)}</b></Card>
            <Card><div className="mu">Bad year (1 in 10) <Hint text="The loss that only 1 year in 10 goes above. Also called P90." /></div><b className="big">{naira(p.p90)}</b></Card>
            <Card><div className="mu">Very bad year (1 in 20) <Hint text="The loss that only 1 year in 20 goes above. Also called P95." /></div><b className="big">{naira(p.p95)}</b></Card>
            <Card className={p.appetite_status === 'exceeds' ? 'bad' : ''}><div className="mu">Against your {naira(p.appetite)} appetite <Hint text="The most loss the organisation is willing to expect in a year, set on the Settings page." /></div>
              <b className="big">{p.appetite_status === 'exceeds' ? 'Exceeds appetite' : 'Within appetite'}</b>
              <div className="mu small">{p.appetite_status === 'exceeds' ? `${naira(-p.appetite_remaining)} over` : `${naira(p.appetite_remaining)} to spare`}</div></Card>
          </div>
          <Card className="plain">
            <h3>What this means</h3>
            <p>Expect to lose about {naira(p.residual)} a year across {p.count} scenario{p.count === 1 ? '' : 's'}; without any controls it would be about {naira(p.inherent)}. Your controls cut it by {pct(p.effectiveness)}.</p>
            <p>The combined 1-in-10 year is {naira(p.p90)}, not the {naira(p.sum_of_p90)} you would get by adding each scenario's own 1-in-10 figure: bad years rarely all happen together.</p>
            {d.excluded > 0 && <p className="mu">{d.excluded} scenario{d.excluded === 1 ? '' : 's'} not counted because {d.excluded === 1 ? 'it is' : 'they are'} not approved.</p>}
          </Card>
          <Card>
            <h3>Risks by exposure</h3>
            <p className="mu">Biggest first. The controls level shows how many linked controls are in place. Select a scenario to open it.</p>
            <table>
              <thead><tr><th>Scenario</th><th>Without controls</th><th>Left after controls</th><th>Controls level</th><th>Level</th></tr></thead>
              <tbody>
                {d.scenarios.map((s) => (
                  <tr key={s.id}>
                    <td><button className="link" onClick={() => onOpen(s.id)}><b>{s.code}</b> {s.name}</button>
                      <div className="mu small">Controls cut {pct(s.effectiveness)} of the risk</div></td>
                    <td>{naira(s.inherent)}</td><td>{naira(s.residual)}</td>
                    <td><span className={`pill ctl-${s.controls_level.toLowerCase()}`}>{s.controls_level}</span>
                      <div className="mu small">{s.controls_note}</div></td>
                    <td><LevelPill level={s.level} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          <Card>
            <h3>Chance of losing more than each amount in a year</h3>
            <ExceedanceChart points={p.exceedance} appetite={p.appetite} />
            <p className="mu small">The dashed line is your appetite of {naira(p.appetite)} a year. The curve shows the chance that losses in one year pass any amount on the line below.</p>
          </Card>
          <Card>
            <h3>Suggested next steps</h3>
            {d.next_steps.length === 0 ? <p className="mu">Nothing needs your attention today.</p> : (
              <table>
                <tbody>
                  {d.next_steps.map((step) => (
                    <tr key={step.kind}>
                      <td>{step.text}</td>
                      <td className="actions">
                        {step.kind === 'controls'
                          ? <button className="btn" onClick={goLibrary}>Open the library</button>
                          : <button className="btn" onClick={goScenarios}>Open scenarios</button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        </>
      )}
      <p className="mu small">Calculated live from the saved scenarios: {d.n.toLocaleString()} simulated years each, {d.distribution}. Small differences from a single scenario's own run are normal sampling noise.</p>
    </>
  );
}

/** A small question mark with the plain-words meaning of a number. */
function Hint({ text }: { text: string }) {
  return <span className="hint" title={text} aria-label={text} role="img">?</span>;
}