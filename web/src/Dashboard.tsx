import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, getDashboard } from './api';
import { Card, ExceedanceChart, LevelPill } from './components';
import { naira, pct } from './format';
import { ReviewButton } from './ReviewButton';
import { EvidenceBrowser } from './EvidenceBrowser';
import { ResearchResults } from './ResearchResults';
import type { Dashboard as Dash } from './types';

interface Props { canEdit: boolean; onOpen: (id: string) => void; goScenarios: () => void; goLibrary: () => void; onSessionEnded: () => void }
export default function Dashboard({ canEdit, onOpen, goScenarios, goLibrary, onSessionEnded }: Props) {
  const [d, setD] = useState<Dash | null>(null);
  const [drafts, setDrafts] = useState<boolean | undefined>(undefined);
  const [error, setError] = useState('');
  const [showEvidence, setShowEvidence] = useState(false);
  const [showResearch, setShowResearch] = useState(false);

  const load = useCallback(async () => {
    try { setD(await getDashboard(drafts)); setError(''); }
    catch (e) { if (e instanceof AuthError) onSessionEnded(); else setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.'); }
  }, [drafts, onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  if (error) return <div role="alert" className="err block">{error}</div>;
  if (!d) return <p className="mu">Loading…</p>;

  const p = d.portfolio;

  return (
    < >
      <div className="head"><div><h1>Dashboard</h1>
        <p className="mu">All of this organisation's scenarios added together.</p></div>
        <label className="radio"><input type="checkbox" checked={d.include_drafts} onChange={(e) => setDrafts(e.target.checked)} /> Include draft scenarios</label></div>
      {!p ? (
        <Card>
          <h2>{d.excluded > 0 ? 'No approved scenarios yet' : 'Nothing to show yet'}</h2>
          <p className="mu">{d.excluded > 0 ? `${d.excluded} draft scenario${d.excluded === 1 ? ' is' : 's are'} not counted. Tick "Include draft scenarios" to see them.` : 'Start by adding the controls you have, then create your first scenario.'}</p>
          <p className="row"><button className="btn" onClick={goLibrary}>Control library</button>
            <button className="btn pri" onClick={goScenarios}>{canEdit ? 'Create a scenario' : 'View scenarios'}</button></p>
        </Card>
      ) : (
        <>
          <div className="kpis">
            <Card><div className="mu">Expected loss a year</div><b className="big">{naira(p.residual)}</b></Card>
            <Card><div className="mu">Bad year (1 in 10)</div><b className="big">{naira(p.p90)}</b></Card>
            <Card><div className="mu">Very bad year (1 in 20)</div><b className="big">{naira(p.p95)}</b></Card>
            <Card className={p.appetite_status === 'exceeds' ? 'bad' : ''}><div className="mu">Against your {naira(p.appetite)} appetite</div>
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
            <h3>Scenarios, biggest first</h3>
            <table>
              <thead><tr><th>Scenario</th><th>Without controls</th><th>Average a year</th><th>Controls cut</th><th>Level</th></tr></thead>
              <tbody>
                {d.scenarios.map((s) => (
                  <tr key={s.id}>
                    <td><button className="link" onClick={() => onOpen(s.id)}><b>{s.code}</b> {s.name}</button></td>
                    <td>{naira(s.inherent)}</td><td>{naira(s.residual)}</td><td>{pct(s.effectiveness)}</td><td><LevelPill level={s.level} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          <Card><h3>Chance of losing more than each amount in a year</h3><ExceedanceChart points={p.exceedance} appetite={p.appetite} /></Card>
        </>
      )}
      {p && (
        <>
          <ReviewButton scenarioId={d.scenarios[0]?.id || ''} canEdit={canEdit} role={canEdit ? 'analyst' : 'viewer'} onReview={() => { setShowEvidence(false); setShowResearch(false); }} disabled={!canEdit} />
          <button className="btn" onClick={() => setShowEvidence(true)}>{showEvidence ? 'Hide evidence' : 'Evidence library'}</button>
          <button className="btn" onClick={() => setShowResearch(true)}>{showResearch ? 'Hide research' : 'AI research'}</button>
          {showEvidence && <EvidenceBrowser scenarioId={d.scenarios[0]?.id || ''} onEvidenceSelect={() => { setShowEvidence(false); }} canEdit={canEdit} />}
          {showResearch && <ResearchResults suggestions={[]} onViewSource={() => { setShowResearch(false); }} canEdit={canEdit} />}
        </>
      )}
      <p className="mu small">Calculated live from the saved scenarios: {d.n.toLocaleString()} simulated years each, {d.distribution}. Small differences from a single scenario's own run are normal sampling noise.</p>
    </>
  );
}