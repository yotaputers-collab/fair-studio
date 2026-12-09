import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, listSkills, type Skill } from './api';
import { Card } from './components';
import { ResearchResults } from './ResearchResults';

interface Props { canEdit: boolean; onSessionEnded: () => void }

export default function AgentWorkspace({ canEdit, onSessionEnded }: Props) {
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try { setSkills(await listSkills()); }
    catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }, [onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  return (
    <>
      <div className="head"><div><h1>Agent workspace</h1>
        <p className="mu">The AI skills your organisation has, and the sources behind its suggestions.</p></div></div>
      {error && <div role="alert" className="err block">{error}</div>}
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
      <ResearchResults suggestions={[]} onViewSource={() => {}} canEdit={canEdit} />
    </>
  );
}
