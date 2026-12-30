import { useCallback, useEffect, useState } from 'react';
import { api, formatDate, formatPaise } from '../../api';
import { STATUS_LABELS, stageLabel, type IndentApproval, type IndentRecord } from './types';

export default function PendingApprovalsView({
  onOpenIndent,
  onNotify,
}: {
  onOpenIndent: (indentId: string, initialTab?: string) => void;
  onNotify: (msg: string, type: 'success' | 'error' | 'info') => void;
}) {
  const [myApprovals, setMyApprovals] = useState<IndentApproval[]>([]);
  const [inReview, setInReview] = useState<IndentRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [decisionTarget, setDecisionTarget] = useState<{
    approval: IndentApproval;
    mode: 'approve' | 'reject' | 'return';
  } | null>(null);
  const [remarks, setRemarks] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [mineRes, listRes] = await Promise.all([
        api.get<IndentApproval[]>('/api/v1/approvals/my-pending'),
        api.get<IndentRecord[]>('/api/v1/indents?status=SUBMITTED,TECHNICAL_REVIEW,FINANCIAL_REVIEW,FINAL_APPROVAL&limit=50'),
      ]);
      setMyApprovals(Array.isArray(mineRes.data) ? mineRes.data : []);
      setInReview(Array.isArray(listRes.data) ? listRes.data : []);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to load pending approvals.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function submitDecision() {
    if (!decisionTarget) return;
    if ((decisionTarget.mode === 'reject' || decisionTarget.mode === 'return') && !remarks.trim()) {
      onNotify('Please enter remarks before rejecting or returning an indent.', 'error');
      return;
    }
    setBusy(true);
    try {
      const { approval, mode } = decisionTarget;
      await api.post(
        `/api/v1/indents/${approval.indent_id}/approvals/${approval.approval_id}/${mode}`,
        { remarks: remarks.trim() },
      );
      onNotify(
        mode === 'approve'
          ? `Approved ${stageLabel(approval.stage)} for ${approval.indent_number}.`
          : mode === 'reject'
          ? `Rejected ${approval.indent_number}.`
          : `Returned ${approval.indent_number} for correction.`,
        'success',
      );
      setDecisionTarget(null);
      setRemarks('');
      void load();
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Could not record decision.', 'error');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ind-wrap">
      <div className="ws-welcome">
        <div>
          <span className="ws-eyebrow">APPROVAL WORKFLOW</span>
          <h1>Pending Approvals</h1>
          <p>Review technical, financial, and final authority approval requests with full audit logging.</p>
        </div>
        <button type="button" className="company-secondary" onClick={() => void load()} disabled={loading}>
          ↻ Refresh
        </button>
      </div>

      {error && <div className="company-error">{error}</div>}

      <section className="ws-card">
        <div className="ws-card-head">
          <div>
            <span className="ws-eyebrow">ACTION REQUIRED</span>
            <h2>Assigned To Me / My Role ({myApprovals.length})</h2>
          </div>
        </div>
        {loading ? (
          <div className="ind-skeleton" style={{ height: 90 }} />
        ) : myApprovals.length === 0 ? (
          <div className="ind-empty">
            <strong>All caught up</strong>
            There are no pending approval stages waiting on your account right now.
          </div>
        ) : (
          <div className="ind-table-scroll">
            <table className="ind-table">
              <thead>
                <tr>
                  <th>Indent No.</th>
                  <th>Title</th>
                  <th>Stage</th>
                  <th>Priority</th>
                  <th>Est. Budget</th>
                  <th>Requested</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {myApprovals.map((ap) => (
                  <tr key={ap.approval_id}>
                    <td><strong>{ap.indent_number}</strong></td>
                    <td>
                      <span className="ind-row-title">{ap.indent_title || ap.indent_id}</span>
                      <span className="ind-row-sub">{ap.department || ap.principal_org_name || '—'}</span>
                    </td>
                    <td>
                      <span className={`ind-badge ind-status-${ap.stage}`}>{stageLabel(ap.stage)}</span>
                    </td>
                    <td>
                      {ap.indent_priority && (
                        <span className={`ind-badge ind-priority-${ap.indent_priority}`}>
                          {ap.indent_priority.toUpperCase()}
                        </span>
                      )}
                    </td>
                    <td>{formatPaise(ap.estimated_budget_paise)}</td>
                    <td>{formatDate(ap.created_at)}</td>
                    <td>
                      <div className="ind-actions-cell">
                        <button type="button" className="ws-action-btn" onClick={() => onOpenIndent(ap.indent_id, 'approvals')}>
                          Inspect
                        </button>
                        <button type="button" className="ws-action-btn success" onClick={() => { setDecisionTarget({ approval: ap, mode: 'approve' }); setRemarks(''); }}>
                          Approve
                        </button>
                        <button type="button" className="ws-action-btn" onClick={() => { setDecisionTarget({ approval: ap, mode: 'return' }); setRemarks(''); }}>
                          Return
                        </button>
                        <button type="button" className="ws-action-btn danger" onClick={() => { setDecisionTarget({ approval: ap, mode: 'reject' }); setRemarks(''); }}>
                          Reject
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ws-card">
        <div className="ws-card-head">
          <div>
            <span className="ws-eyebrow">IN PROGRESS</span>
            <h2>All Indents Under Review ({inReview.length})</h2>
          </div>
        </div>
        {inReview.length === 0 ? (
          <div className="ind-empty">No indents are currently in review.</div>
        ) : (
          <div className="ind-table-scroll">
            <table className="ind-table" style={{ minWidth: 620 }}>
              <thead>
                <tr>
                  <th>Indent No.</th>
                  <th>Title</th>
                  <th>Department</th>
                  <th>Current Stage</th>
                  <th>Est. Budget</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {inReview.map((ind) => (
                  <tr key={ind.indent_id}>
                    <td><strong>{ind.indent_number}</strong></td>
                    <td>{ind.title}</td>
                    <td>{ind.department}</td>
                    <td><span className={`ind-badge ind-status-${ind.status}`}>{STATUS_LABELS[ind.status] ?? ind.status}</span></td>
                    <td>{formatPaise(ind.estimated_budget_paise)}</td>
                    <td>
                      <button type="button" className="ws-action-btn" onClick={() => onOpenIndent(ind.indent_id, 'approvals')}>
                        View Approvals
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {decisionTarget && (
        <div className="ind-modal-backdrop" onClick={() => setDecisionTarget(null)}>
          <div className="ind-modal narrow" onClick={(e) => e.stopPropagation()}>
            <div className="ind-modal-head">
              <div>
                <span className="ws-eyebrow">{stageLabel(decisionTarget.approval.stage).toUpperCase()}</span>
                <h2>
                  {decisionTarget.mode === 'approve' ? 'Approve' : decisionTarget.mode === 'reject' ? 'Reject' : 'Return for Correction'} — {decisionTarget.approval.indent_number}
                </h2>
              </div>
              <button type="button" className="ind-modal-close" onClick={() => setDecisionTarget(null)}>×</button>
            </div>
            <div className="ind-modal-body">
              <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
                <span>
                  Approval Remarks {decisionTarget.mode !== 'approve' && <strong style={{ color: '#b91c1c' }}>*</strong>}
                </span>
                <textarea
                  rows={4}
                  value={remarks}
                  onChange={(e) => setRemarks(e.target.value)}
                  placeholder="Enter your technical, financial, or authority review comments…"
                  style={{ border: '1px solid #cbd5e1', borderRadius: 10, padding: 10, fontFamily: 'inherit', fontSize: 13 }}
                />
              </label>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button type="button" className="company-secondary" onClick={() => setDecisionTarget(null)}>Cancel</button>
                <button
                  type="button"
                  className={decisionTarget.mode === 'reject' ? 'ws-action-btn danger' : 'company-primary'}
                  disabled={busy}
                  onClick={() => void submitDecision()}
                >
                  {busy ? 'Saving…' : decisionTarget.mode === 'approve' ? 'Confirm Approval' : decisionTarget.mode === 'reject' ? 'Confirm Rejection' : 'Return Indent'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
