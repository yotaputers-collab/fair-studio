import { useCallback, useEffect, useState } from 'react';
import { ApiError, AuthError, listEvidence } from './api';
import type { EvidenceItem } from './EvidenceBrowser';
import { EvidenceBrowser } from './EvidenceBrowser';

interface Props { onSessionEnded: () => void }

export default function EvidenceLibraryPage({ onSessionEnded }: Props) {
  const [items, setItems] = useState<EvidenceItem[] | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      const rows = await listEvidence();
      setItems(rows.map((r) => ({
        id: r.id,
        title: [r.title, r.year ? `(${r.year})` : ''].filter(Boolean).join(' '),
        source: r.publisher || r.type || 'Unknown source',
        confidence: r.reliability || 'unknown',
      })));
    } catch (e) {
      if (e instanceof AuthError) { onSessionEnded(); return; }
      setError(e instanceof ApiError ? e.message : 'Something went wrong. Please try again.');
    }
  }, [onSessionEnded]);
  useEffect(() => { void load(); }, [load]);

  return (
    <>
      <div className="head"><div><h1>Evidence library</h1>
        <p className="mu">Sources your organisation can use as the basis for AI suggestions and estimates.</p></div></div>
      {error && <div role="alert" className="err block">{error}</div>}
      {items === null ? <p className="mu">Loading…</p>
        : <EvidenceBrowser scenarioId={null} evidence={items} canEdit={false} onEvidenceSelect={() => {}} />}
    </>
  );
}
