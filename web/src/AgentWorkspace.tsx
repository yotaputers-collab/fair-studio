import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, listScenarios, listSkills, suggestInputs, type AiSuggestResult, type Skill } from './api';
import type { ScenarioRow } from './types';
import { Card } from './components';
import { ResearchResults, type ResearchSuggestion } from './ResearchResults';

interface Props { canEdit: boolean; onSessionEnded: () => void; goProposals?: () => void }

function formatValue(value: unknown): string {
  if (Array.isArray(value) && value.length === 3 && value.every((v) => typeof v === 'number')) {
    return (value as number[]).map((v) => (Math.abs(v) < 1 ? v.toFixed(3) : v.toFixed(0))).join(' / ');
  }
  return typeof value === 'object' ? JSON.stringify(value) : String(value ?? '');
}

function toRows(out: AiSuggestResult): ResearchSuggestion[] {
  return out.suggestions.map((s) => ({
    factor: s.target,
    value: formatValue(s.value),
    basis: s.basis.map((b) => b.reference).join('; ') + (s.gaps.length ? ` — still missing: ${s.gaps.join('; ')}` : ''),
    confidence: (['high', 'medium', 'low'].includes(s.confidence) ? s.confidence : 'low') as ResearchSuggestion['confidence'],
    sourceUrl: s.basis.find((b) => b.url.startsWith('http'))?.url,
  }));
}

/** Analyst page: ask the AI for input ranges for one scenario, and see the basis for each one. */
export default function AgentWorkspace({ canEdit, onSessionEnded, goProposals }: Props) {
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioRow[]>([]);
  const [scenarioId, setScenarioId] = useState('');
  const [result, setResult] = useState<AiSuggestResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [s, sc] = await Promise.all([listSkills(), listScenarios()]);
      setSkills(s);
      setScenarios(sc);
      setScenarioId((id) => id || (sc[0]?.id ?? ''));
    } catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }, [onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  async function ask() {
    if (!scenarioId) return;
    setError(''); setResult(null); setBusy(true);
    try {
      setResult(await suggestInputs(scenarioId));
    } catch (e) {
      if (e instanceof AuthError) onSessionEnded();
      else setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    } finally { setBusy(false); }
  }

  return (
    <>
      <div className="head"><div><h1>Agent workspace</h1>
        <p className="mu">The AI skills your organisation has, and the sources behind its suggestions.</p></div></div>
      {error && <div role="alert" className="err block">{error}</div>}

      <Card>
        <h3>Ask the AI for input ranges</h3>
        <p className="mu">Choose a scenario. The AI looks for evidence, then suggests ranges and shows the basis for each one.</p>
        {scenarios.length === 0 ? <p className="mu">No scenarios yet. Create one first.</p> : (
          <>
            <div>
              <label htmlFor="aw-scn">Scenario</label>
              <select id="aw-scn" value={scenarioId} onChange={(e) => setScenarioId(e.target.value)}>
                {scenarios.map((s) => <option key={s.id} value={s.id}>{s.code} {s.name}</option>)}
              </select>
            </div>
            <button className="btn pri" type="button" onClick={() => void ask()} disabled={busy || !scenarioId}>
              {busy ? 'The AI is working…' : 'Get AI suggestions'}
            </button>
          </>
        )}
        {busy && <p className="mu small">This can take up to a minute.</p>}
        {result && result.messages.length > 0 && (
          <div className="note">{result.messages.map((m, i) => <p key={i}>{m}</p>)}</div>
        )}
        {result && !result.search_ready && (
          <p className="mu small">Web search is not set up, so the AI cannot cite web sources. Add a Tavily key on the AI settings page.</p>
        )}
        {result && result.pending.length > 0 && (
          <p className="note">
            {result.pending.length} proposal(s) are waiting for a person to approve them.{' '}
            {goProposals && <button className="btn" type="button" onClick={goProposals}>Go to AI proposals</button>}
          </p>
        )}
        {result && result.rejected.length > 0 && (
          <div className="err block" role="alert">
            {result.rejected.length} suggestion(s) were rejected by the platform rules:{' '}
            {result.rejected.map((r) => `${r.target} — ${r.reason}`).join('; ')}
          </div>
        )}
      </Card>

      <ResearchResults suggestions={result ? toRows(result) : []} onViewSource={() => {}} canEdit={canEdit} />

      <Card>
        <h3>AI skills</h3>
        {skills === null ? <p className="mu">Loading…</p> : skills.length === 0 ? (
          <p className="mu">No AI skills are installed.</p>
        ) : (
          <table>
            <thead><tr><th>Skill</th><th>What it does</th><th>Tools</th></tr></thead>
            <tbody>
              {skills.map((s) => (
                <tr key={s.name}>
                  <td><b>{s.name}</b></td>
                  <td className="mu">{s.description}</td>
                  <td className="mu">{s.tools.join(', ') || 'None'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}
