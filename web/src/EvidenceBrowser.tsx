import { useState } from 'react';

export interface EvidenceItem {
  id: string;
  title: string;
  source: string;
  confidence: string;
}

export interface EvidenceBrowserProps {
  scenarioId: string | null;
  onEvidenceSelect: (evidenceId: string) => void;
  canEdit: boolean;
  /** Sources already attached to the scenario. Passed by the parent until a load endpoint exists. */
  evidence?: EvidenceItem[];
}

export function EvidenceBrowser({ onEvidenceSelect, canEdit, evidence = [] }: EvidenceBrowserProps) {
  const [selected, setSelected] = useState<string | null>(null);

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
                  <button
                    className="btn"
                    onClick={() => {
                      setSelected(e.id);
                      onEvidenceSelect(e.id);
                    }}
                  >
                    {selected === e.id ? 'Selected' : 'Link/Unlink'}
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
