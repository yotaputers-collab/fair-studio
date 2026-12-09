export interface ResearchSuggestion {
  factor: string;
  value: string;
  basis: string;  // description of source
  confidence: 'high' | 'medium' | 'low';
  sourceUrl?: string;
}

export interface ResearchResultsProps {
  suggestions: ResearchSuggestion[];
  onViewSource: (url: string) => void;
  canEdit: boolean;
}

export function ResearchResults({ suggestions, onViewSource, canEdit }: ResearchResultsProps) {
  if (suggestions.length === 0) {
    return (
      <div className="card">
        <h3>AI basis for suggestions</h3>
        <p className="mu">No AI suggestions yet. When the AI recommends inputs, the sources behind them appear here.</p>
      </div>
    );
  }

  return (
    <div className="card">
      <h3>AI basis for suggestions</h3>
      <p className="mu small">
        The AI recommends these inputs based on the following evidence.{' '}
        {' '}
        {suggestions.some((s) => s.confidence === 'high') ? 'High-confidence sources.' : 'Lower confidence - add better data to improve.'}
      </p>
      <table>
        <thead>
          <tr>
            <th>Factor</th>
            <th>Recommended</th>
            <th>Basis</th>
            <th>Confidence</th>
            <th>Source</th>
          </tr>
        </thead>
        <tbody>
          {suggestions.map((s, i) => (
            <tr key={i}>
              <td>{s.factor}</td>
              <td>{s.value}</td>
              <td className="mu">{s.basis}</td>
              <td>
                <span
                  className={s.confidence === 'high' ? 'pill st-high' : s.confidence === 'medium' ? 'pill st-medium' : 'pill st-low'}
                >
                  {s.confidence}
                </span>
              </td>
              <td>
                {s.sourceUrl && (
                  <a
                    href={s.sourceUrl}
                    target="_blank"
                    rel="noopener"
                    className="link"
                    onClick={() => s.sourceUrl && onViewSource(s.sourceUrl)}
                  >
                    View source
                  </a>
                )}<span className="mu">•</span> Internal data
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {canEdit && (
        <p className="note">
          Suggestions are pending until a person approves. Use the approval workflow to accept or request changes.
        </p>
      )}
    </div>
  );
}
