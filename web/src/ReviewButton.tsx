import { useCallback } from 'react';
import { request } from './api';

export interface ReviewButtonProps {
  scenarioId: string | null;
  canEdit: boolean;
  role: 'analyst' | 'reviewer' | 'viewer';
  onReview: (decision: 'approved' | 'changes_requested' | 'rejected') => void;
  disabled?: boolean;
}

export function ReviewButton({ scenarioId, canEdit, role, onReview, disabled = false }: ReviewButtonProps) {
  const submitReview = useCallback(() => {
    if (!scenarioId) return;
    if (role === 'analyst') {
      request('POST', `/scenarios/${scenarioId}/review`, { decision: 'changes_requested' });
      onReview('changes_requested');
    } else if (role === 'reviewer') {
      // Reviewer decides: ask what decision, or show modal
      const decision = window.prompt('Approve, request changes, or reject?');
      if (decision && /^approved|changes_requested|rejected$/i.test(decision)) {
        request('POST', `/scenarios/${scenarioId}/review`, { decision: decision as 'approved' | 'changes_requested' | 'rejected' });
        onReview(decision as 'approved' | 'changes_requested' | 'rejected');
      }
    }
  }, [scenarioId, role, onReview]);

  if (!scenarioId || !canEdit) return null;

  return (
    <button
      className="btn"
      onClick={submitReview}
      disabled={disabled}
      aria-label={role === 'analyst' ? 'Submit scenario for review' : 'Review scenario'}
    >
      {role === 'analyst' ? 'Submit for review' : `Review (${role})`}
    </button>
  );
}