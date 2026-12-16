import { useCallback, useEffect, useState } from 'react';
import {
  ApiError, AuthError, approveAiChange, askAgent, listScenarios, listSkills, rejectAiChange,
  type AgentAskResult, type AiChange, type Skill,
} from './api';
import { Card } from './components';
import type { AgentTrace, ScenarioRow } from './types';

interface Props { projectId: string; canEdit: boolean; onSessionEnded: () => void; goProposals?: () => void }

interface Turn { role: 'you' | 'agent'; text: string }

const TRY_ASKING = [
  'Do we have MFA for all staff?',
  'Which controls do we need for phishing?',
  'What does our organisation context say?',
];
const SKILL_GROUP: Record<string, string> = {
  'fair-quantification': 'Numbers and results',
  'context-asset-insights': 'Your context and risks',
  'evidence-research': 'Finding sources',
};
const TOOL_TEXT: Record<string, string> = {
  'fair.simulate': 'ran the numbers',
  'control.lookup': 'looked up a control',
  'asset.insights': 'read your context and assets',
  'research.search': 'searched the web',
  'research.fetch': 'read a web page',
  'research.derive_estimate': 'derived a range from data',
};
const CHANGE_TEXT: Record<string, string> = {
  'fair.propose_value': 'Change a risk value',
  'evidence.propose_add': 'Add a source',
  'control.propose_add': 'Add a control',
  'control.propose_change': 'Change a control effect',
};

function traceText(t: AgentTrace): string {
  switch (t.type) {
    case 'run_started': return 'Question received';
    case 'tool_run': return `Used ${t.tool} (${TOOL_TEXT[t.tool] ?? 'a tool'})`;
    case 'change_proposed': return `Proposed a change with ${t.tool}`;
    case 'suggestion': return `Suggestion: ${t.target}`;
    case 'suggestion_rejected': return `A suggestion had no basis: ${t.reason}`;
    case 'tool_denied': return `Refused ${t.tool}: ${t.reason}`;
    case 'run_finished': return 'Answer ready';
    default: return t.type;
  }
}

/** Ask the agent a question. See its basis, its caveats, the changes it proposes, and the run trace. */
export default function AgentWorkspace({ projectId, canEdit, onSessionEnded, goProposals }: Props) {
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioRow[]>([]);
  const [scenarioId, setScenarioId] = useState('');
  const [question, setQuestion] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [last, setLast] = useState<AgentAskResult | null>(null);
  const [pending, setPending] = useState<AiChange[]>([]);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [s, sc] = await Promise.all([listSkills(), listScenarios(projectId)]);
      setSkills(s);
      setScenarios(sc);
      setScenarioId((cur) => (sc.some((x) => x.id === cur) ? cur : ''));
    } catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }, [projectId, onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  async function run(text: string) {
    const q = text.trim();
    if (!q || busy || !canEdit) return;
    setError(''); setNotice(''); setLast(null); setPending([]); setBusy(true);
    setTurns((old) => [...old, { role: 'you', text: q }, { role: 'agent', text: 'Working…' }]);
    try {
      const out = await askAgent(q, scenarioId || null, projectId);
      setLast(out);
      setPending(out.pending);
      setTurns((old) => [...old.slice(0, -1),
        ...(out.messages.length > 0 ? out.messages.map((m) => ({ role: 'agent' as const, text: m }))
          : [{ role: 'agent' as const, text: 'The AI gave no answer. Read the run trace for what it tried.' }])]);
      setQuestion('');
    } catch (e) {
      setTurns((old) => old.slice(0, -1));
      if (e instanceof AuthError) onSessionEnded();
      else setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    } finally { setBusy(false); }
  }

  async function decide(c: AiChange, approve: boolean) {
    setError(''); setNotice('');
    try {
      await (approve ? approveAiChange(c.id) : rejectAiChange(c.id));
      setPending((old) => old.filter((x) => x.id !== c.id));
      setNotice(approve ? 'Change approved and applied.' : 'Change rejected. Nothing was changed.');
    } catch (e) {
      if (e instanceof AuthError) onSessionEnded();
      else setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }

  const tools = last?.trace.filter((t) => t.type === 'tool_run' && t.tool) ?? [];
  const groups = new Map<string, Skill[]>();
  for (const s of skills ?? []) {
    const name = SKILL_GROUP[s.name] ?? 'Other skills';
    groups.set(name, [...(groups.get(name) ?? []), s]);
  }

  return (
    <>
      <div className="head"><div><h1>Agent workspace</h1>
        <p className="mu">Ask a question. The agent uses your own facts, shows its basis and the gaps, and asks you before it changes anything.</p></div></div>
      {error && <div role="alert" className="err block">{error}</div>}
      {notice && <p role="status" className="note">{notice}</p>}

      <div className="ws">
        <aside>
          <Card className="rail">
            <h3>Skills</h3>
            {skills === null ? <p className="mu small">Loading…</p> : (
              [...groups.entries()].map(([group, list]) => (
                <div key={group} className="skill-group">
                  <h4>{group}</h4>
                  {list.map((s) => (
                    <div key={s.name} className="skill">
                      <b>{s.name.replace(/-/g, ' ')}</b>
                      <div className="mu small">{s.description}</div>
                    </div>
                  ))}
                </div>
              ))
            )}
          </Card>
        </aside>

        <section>
          <Card>
            <label htmlFor="aw-scn">About a scenario (optional)</label>
            <select id="aw-scn" value={scenarioId} onChange={(e) => setScenarioId(e.target.value)}>
              <option value="">No scenario: the whole project</option>
              {scenarios.map((s) => <option key={s.id} value={s.id}>{s.code} {s.name}</option>)}
            </select>

            <div className="chips try">
              {TRY_ASKING.map((q) => (
                <button key={q} className="chip" onClick={() => void run(q)} disabled={!canEdit || busy}>{q}</button>
              ))}
            </div>

            <div className="chat" aria-live="polite">
              {turns.length === 0 ? (
                <p className="mu">Ask a question, or use one of the chips above.</p>
              ) : turns.map((t, i) => (
                <div key={i} className={`msg ${t.role}`}><span>{t.role === 'you' ? 'You' : 'Agent'}</span><p>{t.text}</p></div>
              ))}
              {tools.length > 0 && (
                <div className="chips">
                  {tools.map((t, i) => <span key={i} className="chip tool">{t.tool}</span>)}
                </div>
              )}
            </div>

            {last && last.suggestions.length > 0 && (
              <div className="basis-block">
                <h4>Basis</h4>
                {last.suggestions.map((s, i) => (
                  <div key={i} className="basis">
                    <div><b>{s.target}</b> <span className={`pill conf-${s.confidence === 'high' ? 'high' : s.confidence === 'medium' ? 'medium' : 'low'}`}>{s.confidence}</span></div>
                    <div className="small"><b>Source:</b> {s.basis.length > 0
                      ? s.basis.map((b) => b.reference).join('; ') : 'none found'}</div>
                    <div className="small mu"><b>Caveat:</b> {s.gaps.length > 0 ? s.gaps.join('; ') : 'no gaps were listed'}</div>
                  </div>
                ))}
              </div>
            )}
            {last && !last.search_ready && (
              <p className="mu small">Web search is not set up, so the AI cannot cite web sources. An admin can add a Tavily key on the AI settings page.</p>
            )}

            <form className="ask" onSubmit={(e) => { e.preventDefault(); void run(question); }}>
              <label htmlFor="aw-q">Your question</label>
              <input id="aw-q" value={question} onChange={(e) => setQuestion(e.target.value)}
                placeholder="For example: do we have MFA for all staff?" />
              <button className="btn pri" type="submit" disabled={!canEdit || busy || !question.trim()}>
                {busy ? 'The agent is working…' : 'Ask'}
              </button>
            </form>
            {!canEdit && <p className="warn">Your role cannot ask the agent. Ask an organisation admin for the Analyst role.</p>}
          </Card>
        </section>

        <aside>
          <Card>
            <h3>Waiting for you</h3>
            {pending.length === 0 ? <p className="mu small">No change is waiting for approval.</p> : pending.map((c) => (
              <div key={c.id} className="approval">
                <b>{CHANGE_TEXT[c.tool] ?? c.tool}</b>
                <p className="mu small">{c.reason || 'No reason given.'}</p>
                <div className="row">
                  <button className="btn pri" onClick={() => void decide(c, true)}>Approve</button>
                  <button className="btn" onClick={() => void decide(c, false)}>Reject</button>
                </div>
              </div>
            ))}
            {pending.length > 0 && goProposals && (
              <p className="small"><button className="link" onClick={goProposals}>See every proposal</button></p>
            )}
          </Card>

          <Card>
            <h3>Run trace</h3>
            {!last ? <p className="mu small">The steps appear here after you ask a question.</p> : (
              <ol className="trace-list">
                {last.trace.map((t, i) => <li key={i}>{traceText(t)}</li>)}
              </ol>
            )}
            {last && last.denied.length > 0 && (
              <p className="mu small">Some steps were refused: {last.denied.map((d) => `${d.tool} — ${d.reason}`).join('; ')}</p>
            )}
          </Card>
        </aside>
      </div>
    </>
  );
}
