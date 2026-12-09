import { useCallback, useState, useEffect } from 'react';
import { request } from './api';

export interface EvidenceBrowserProps {
  scenarioId: string | null;
  onEvidenceSelect: (evidenceId: string) => void;
  canEdit: boolean;
}

export function EvidenceBrowser({ scenarioId, onEvidenceSelect, canEdit }: EvidenceBrowserProps) {
  const [evidence, setEvidence] = useState<Array<{ id: string; title: string; source: string; confidence: string }>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useCallback(async () => {
    if (!scenarioId) return;
    try {
      // Fetch evidence linked to this scenario via API
      const result: any = await request('/api/evidence?scenarioId=' + scenarioId + '&orgId=' + (await request('/api/org/me')).org.id, {});
      const rows = result.data || result;
      setEvidence(rows.map((r: any) => ({
        id: r.evidence_id,
        title: r.title || 'Untitled evidence',
        source: r.source || 'Unknown source',
        confidence: r.confidence || 'medium',
      })));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load evidence');
    } finally {
      setLoading(false);
    }
  }, [scenarioId]);

  useEffect(() => { void setLoading(false); }, []);

  if (loading) return <p className="mu">Loading evidence…</p>;
  if (error) return <p className="err">{error}</p>;
  if (evidence.length === 0) return <p className="mu">No evidence attached yet.</p>;

  return (
    <div className="card">
      <h3>Evidence library ({evidence.length})</h3>
      <table>
        <thead>
          <tr>
            <th>Source</th>
            <th>Confidence</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {evidence.map((e) => (
            <tr key={e.id}>
              <td><b>{e.source}</b></td>
              <td>{e.confidence}</td>
              <td>
                {canEdit && (
                  <button className="btn" onClick={() => onEvidenceSelect(e.id)}>
                    Link/Unlink
                  </button>
                )}
                <span className="mu">{e.title}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}