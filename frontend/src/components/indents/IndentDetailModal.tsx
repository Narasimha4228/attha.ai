import { useCallback, useEffect, useState } from 'react';
import { api, formatDate, formatPaise } from '../../api';
import type { AuthUser } from '../../types';
import {
  DOC_CATEGORIES,
  STATUS_LABELS,
  WORKFLOW_STEPS,
  categoryLabel,
  formatBytes,
  stageLabel,
  type IndentApproval,
  type IndentDetailPayload,
} from './types';

type TabKey = 'overview' | 'boq' | 'documents' | 'approvals' | 'timeline' | 'rfqs' | 'manufacturing';
type ApproverOption = { user_id: string; full_name: string; account_type: string; email: string };
type MatchPreview = { vendor_id: string; company_name: string; score: number; state?: string };

function stepIdx(status: string): number {
  if (status === 'DRAFT' || status === 'RETURNED') return 0;
  if (status === 'SUBMITTED' || status === 'TECHNICAL_REVIEW') return 1;
  if (status === 'FINANCIAL_REVIEW') return 2;
  if (status === 'FINAL_APPROVAL') return 3;
  if (status === 'APPROVED') return 4;
  if (status === 'RFQ_CREATED') return 5;
  return -1;
}

export default function IndentDetailModal({
  indentId,
  initialTab,
  user,
  onClose,
  onEdit,
  onChanged,
  onNotify,
}: {
  indentId: string;
  initialTab?: string;
  user: AuthUser;
  onClose: () => void;
  onEdit: (id: string) => void;
  onChanged: () => void;
  onNotify: (msg: string, type: 'success' | 'error' | 'info') => void;
}) {
  const [detail, setDetail] = useState<IndentDetailPayload | null>(null);
  const [tab, setTab] = useState<TabKey>((initialTab as TabKey) || 'overview');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  // Document upload inside detail modal
  const [uploadCat, setUploadCat] = useState('engineering_drawing');
  const [uploadDesc, setUploadDesc] = useState('');

  // Assign Approvers state
  const [showAssign, setShowAssign] = useState(false);
  const [approvers, setApprovers] = useState<ApproverOption[]>([]);
  const [techApprover, setTechApprover] = useState('');
  const [finApprover, setFinApprover] = useState('');
  const [finalApprover, setFinalApprover] = useState('');
  const [assignMode, setAssignMode] = useState<'sequential' | 'parallel' | 'hybrid'>('sequential');

  // Decision remarks state
  const [decisionModal, setDecisionModal] = useState<{ approval: IndentApproval; mode: 'approve' | 'reject' | 'return' } | null>(null);
  const [remarks, setRemarks] = useState('');

  // RFQ generation state
  const [rfqTitle, setRfqTitle] = useState('');
  const [rfqDue, setRfqDue] = useState('');
  const [autoInviteTop, setAutoInviteTop] = useState('3');
  const [matchPreview, setMatchPreview] = useState<MatchPreview[]>([]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<IndentDetailPayload>(`/api/v1/indents/${indentId}`);
      setDetail(res.data);
      setRfqTitle((prev) => prev || `RFQ: ${res.data.indent.title} (${res.data.indent.indent_number})`);
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Unable to load indent details.', 'error');
      onClose();
    } finally {
      setLoading(false);
    }
  }, [indentId, onClose, onNotify]);

  useEffect(() => {
    void load();
  }, [load]);

  async function openAssignModal() {
    setShowAssign(true);
    try {
      const res = await api.get<ApproverOption[]>('/api/v1/indents/approvers');
      setApprovers(Array.isArray(res.data) ? res.data : []);
    } catch {
      setApprovers([]);
    }
  }

  async function submitAssign() {
    const assignments = [];
    if (techApprover) assignments.push({ stage: 'TECHNICAL_REVIEW', approver_user_id: techApprover, sequence_order: 1, required: true });
    if (finApprover) assignments.push({ stage: 'FINANCIAL_REVIEW', approver_user_id: finApprover, sequence_order: assignMode === 'parallel' ? 1 : assignMode === 'hybrid' ? 1 : 2, required: true });
    if (finalApprover) assignments.push({ stage: 'FINAL_APPROVAL', approver_user_id: finalApprover, sequence_order: assignMode === 'parallel' ? 1 : assignMode === 'hybrid' ? 2 : 3, required: true });
    if (assignments.length === 0) {
      onNotify('Select at least one approver.', 'error');
      return;
    }
    setBusy(true);
    try {
      await api.post(`/api/v1/indents/${indentId}/approvals/assign`, { workflow_mode: assignMode, assignments });
      onNotify('Approvers assigned successfully.', 'success');
      setShowAssign(false);
      await load();
      onChanged();
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Failed to assign approvers.', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function submitDecision() {
    if (!decisionModal) return;
    if ((decisionModal.mode === 'reject' || decisionModal.mode === 'return') && !remarks.trim()) {
      onNotify('Remarks are required when rejecting or returning an indent.', 'error');
      return;
    }
    setBusy(true);
    try {
      await api.post(
        `/api/v1/indents/${indentId}/approvals/${decisionModal.approval.approval_id}/${decisionModal.mode}`,
        { remarks: remarks.trim() },
      );
      onNotify(`Approval stage marked as ${decisionModal.mode}.`, 'success');
      setDecisionModal(null);
      setRemarks('');
      await load();
      onChanged();
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Could not submit decision.', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateRfq() {
    setBusy(true);
    try {
      const res = await api.post<{
        rfq: { rfq_id: string };
        match_result?: { matches?: MatchPreview[] };
      }>(`/api/v1/indents/${indentId}/rfqs`, {
        title: rfqTitle.trim() || undefined,
        due_date: rfqDue ? new Date(`${rfqDue}T00:00:00Z`).toISOString() : null,
        run_ai_matching: true,
        auto_invite_top_n: Math.max(0, Math.min(10, Number(autoInviteTop) || 0)),
      });
      setMatchPreview(res.data.match_result?.matches ?? []);
      onNotify(`RFQ ${res.data.rfq.rfq_id} generated and AI manufacturer matching completed!`, 'success');
      await load();
      onChanged();
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Could not generate RFQ.', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleLifecycle(action: 'submit' | 'cancel' | 'hold' | 'resume') {
    setBusy(true);
    try {
      await api.post(`/api/v1/indents/${indentId}/${action}`, action === 'submit' ? {} : { reason: `${action} from indent details` });
      onNotify(`Indent action "${action}" completed.`, 'success');
      await load();
      onChanged();
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : `Could not ${action} indent.`, 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleUploadDoc(file: File) {
    setBusy(true);
    try {
      const fd = new FormData();
      fd.set('file', file);
      fd.set('category', uploadCat);
      fd.set('description', uploadDesc);
      await api.upload(`/api/v1/indents/${indentId}/documents`, fd);
      setUploadDesc('');
      onNotify(`Uploaded ${file.name}.`, 'success');
      await load();
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'File upload failed.', 'error');
    } finally {
      setBusy(false);
    }
  }

  const ind = detail?.indent;
  const vis = detail?.visibility;
  const allowedActions = new Set(vis?.allowed_actions ?? []);
  const visibleTabs = new Set(vis?.visible_tabs ?? ['overview', 'boq', 'documents', 'approvals', 'timeline', 'rfqs', 'manufacturing']);
  const activeIdx = ind ? stepIdx(ind.status) : 0;
  const isHalted = ind?.status === 'REJECTED' || ind?.status === 'CANCELLED';
  const canEdit = allowedActions.has('edit');
  const canUploadDocs = allowedActions.has('upload_documents');
  const canDownload = (docId: string) => `/api/v1/indents/${indentId}/documents/${docId}/download`;
  const mfg = detail?.manufacturing;

  return (
    <div className="ind-modal-backdrop" onClick={onClose}>
      <div className="ind-modal" onClick={(e) => e.stopPropagation()}>
        <div className="ind-modal-head">
          <div>
            {ind ? (
              <>
                <span className="ws-eyebrow">{ind.indent_number} · REV {ind.revision ?? 1}</span>
                <h2>{ind.title}</h2>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 4 }}>
                  <span className={`ind-badge ind-status-${ind.status}`}>{STATUS_LABELS[ind.status] ?? ind.status}</span>
                  <span className={`ind-badge ind-priority-${ind.priority}`}>{ind.priority.toUpperCase()}</span>
                  <span className="ind-row-sub">{ind.department} · {formatPaise(ind.estimated_budget_paise)}</span>
                </div>
              </>
            ) : (
              <h2>Loading Indent…</h2>
            )}
          </div>
          <button type="button" className="ind-modal-close" onClick={onClose}>×</button>
        </div>

        <div className="ind-modal-body">
          {loading || !ind || !detail ? (
            <div className="ind-skeleton" style={{ height: 180 }} />
          ) : (
            <>
              <div className="ind-tracker">
                {WORKFLOW_STEPS.map((st, idx) => {
                  const cls = isHalted && idx === 0
                    ? 'ind-track-step halted'
                    : activeIdx > idx
                    ? 'ind-track-step done'
                    : activeIdx === idx
                    ? 'ind-track-step current'
                    : 'ind-track-step';
                  return <div key={st.key} className={cls}>{st.label}</div>;
                })}
              </div>

              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {canEdit && (
                  <>
                    <button type="button" className="company-secondary" onClick={() => onEdit(ind.indent_id)}>✎ Edit Draft</button>
                    {allowedActions.has('submit') && (
                      <button type="button" className="company-primary" disabled={busy} onClick={() => void handleLifecycle('submit')}>Submit for Approval</button>
                    )}
                  </>
                )}
                {allowedActions.has('assign_approver') && (
                  <button type="button" className="company-secondary" onClick={() => void openAssignModal()}>Assign Approvers</button>
                )}
                {allowedActions.has('approve') && vis?.pending_approval_id && (
                  <>
                    <button
                      type="button"
                      className="ws-action-btn success"
                      onClick={() => {
                        const ap = detail.approvals.find((a) => a.approval_id === vis.pending_approval_id);
                        if (ap) { setDecisionModal({ approval: ap, mode: 'approve' }); setRemarks(''); }
                      }}
                    >
                      ✓ Approve ({stageLabel(vis.pending_stage ?? '')})
                    </button>
                    <button
                      type="button"
                      className="ws-action-btn"
                      onClick={() => {
                        const ap = detail.approvals.find((a) => a.approval_id === vis.pending_approval_id);
                        if (ap) { setDecisionModal({ approval: ap, mode: 'return' }); setRemarks(''); }
                      }}
                    >
                      ↩ Return
                    </button>
                    <button
                      type="button"
                      className="ws-action-btn danger"
                      onClick={() => {
                        const ap = detail.approvals.find((a) => a.approval_id === vis.pending_approval_id);
                        if (ap) { setDecisionModal({ approval: ap, mode: 'reject' }); setRemarks(''); }
                      }}
                    >
                      ✕ Reject
                    </button>
                  </>
                )}
                {allowedActions.has('hold') && (
                  <button type="button" className="company-secondary" disabled={busy} onClick={() => void handleLifecycle('hold')}>Put On Hold</button>
                )}
                {allowedActions.has('resume') && (
                  <button type="button" className="company-primary" disabled={busy} onClick={() => void handleLifecycle('resume')}>Resume Review</button>
                )}
                {allowedActions.has('generate_rfq') && (
                  <button type="button" className="company-primary" onClick={() => setTab('rfqs')}>Generate RFQ &amp; AI Match</button>
                )}
                {allowedActions.has('cancel') && (
                  <button type="button" className="ws-action-btn danger" disabled={busy} onClick={() => void handleLifecycle('cancel')}>Cancel Indent</button>
                )}
              </div>

              <div className="ws-phase-tabs">
                {([
                  ['overview', 'Overview'],
                  ['boq', `BOQ (${detail.items.length})`],
                  ['documents', `Documents (${detail.documents.length})`],
                  ['approvals', `Approval Workflow (${detail.approvals.length})`],
                  ['timeline', `Activity Timeline (${detail.audit_logs.length})`],
                  ['rfqs', `RFQ (${detail.rfqs.length})`],
                  ['manufacturing', 'Manufacturing'],
                ] as [TabKey, string][]).filter(([k]) => visibleTabs.has(k)).map(([k, lbl]) => (
                  <button key={k} type="button" className={tab === k ? 'active' : ''} onClick={() => setTab(k)}>
                    {lbl}
                  </button>
                ))}
              </div>

              {tab === 'overview' && (
                <div className="ws-details-grid">
                  <div className="ws-detail-item"><span className="ws-detail-label">Principal Organisation</span><span className="ws-detail-value">{ind.principal_org_name}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Created By</span><span className="ws-detail-value">{ind.created_by_name}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Category</span><span className="ws-detail-value">{categoryLabel(ind.category)}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Project / Cost Centre</span><span className="ws-detail-value">{ind.project_title || ind.project_cost_centre || '—'}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Manufacturing Arrangement</span><span className="ws-detail-value">{ind.manufacturing_arrangement.replaceAll('_', ' ')}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Workflow Mode</span><span className="ws-detail-value">{(ind.workflow_mode ?? 'sequential').toUpperCase()}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Estimated Budget</span><span className="ws-detail-value">{formatPaise(ind.estimated_budget_paise)}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Required Delivery Date</span><span className="ws-detail-value">{formatDate(ind.required_delivery_date)}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Delivery Location</span><span className="ws-detail-value">{ind.delivery_location || '—'}</span></div>
                  <div className="ws-detail-item"><span className="ws-detail-label">Quality Standards</span><span className="ws-detail-value">{ind.technical_requirements?.quality_standards || '—'}</span></div>
                  <div className="ws-detail-item wide"><span className="ws-detail-label">Requirement Description</span><span className="ws-detail-value">{ind.description}</span></div>
                  {ind.technical_requirements?.technical_specifications && (
                    <div className="ws-detail-item wide"><span className="ws-detail-label">Technical Specifications</span><span className="ws-detail-value">{ind.technical_requirements.technical_specifications}</span></div>
                  )}
                  {ind.inspection_requirements && (
                    <div className="ws-detail-item"><span className="ws-detail-label">Inspection Requirements</span><span className="ws-detail-value">{ind.inspection_requirements}</span></div>
                  )}
                  {ind.packaging_requirements && (
                    <div className="ws-detail-item"><span className="ws-detail-label">Packaging Requirements</span><span className="ws-detail-value">{ind.packaging_requirements}</span></div>
                  )}
                </div>
              )}

              {tab === 'boq' && (
                detail.items.length === 0 ? (
                  <div className="ind-empty">No BOQ items added yet.</div>
                ) : (
                  <div className="ind-table-scroll">
                    <table className="ind-table" style={{ minWidth: 660 }}>
                      <thead>
                        <tr>
                          <th>Item Code</th>
                          <th>Description</th>
                          <th>Qty</th>
                          <th>Unit Price</th>
                          <th>Total</th>
                          <th>Specs / Quality</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.items.map((it) => (
                          <tr key={it.item_id}>
                            <td><strong>{it.item_code}</strong></td>
                            <td>{it.item_description}</td>
                            <td>{it.quantity} {it.unit}</td>
                            <td>{formatPaise(it.estimated_unit_price_paise)}</td>
                            <td><strong>{formatPaise(it.estimated_total_price_paise)}</strong></td>
                            <td className="ind-row-sub">{[it.technical_specifications, it.quality_requirements].filter(Boolean).join(' · ') || '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )
              )}

              {tab === 'documents' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                  {canUploadDocs && (
                  <div className="ind-upload-zone">
                    <div className="ws-form-grid">
                      <label>
                        <span>Category</span>
                        <select value={uploadCat} onChange={(e) => setUploadCat(e.target.value)}>
                          {DOC_CATEGORIES.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
                        </select>
                      </label>
                      <label>
                        <span>Description</span>
                        <input value={uploadDesc} onChange={(e) => setUploadDesc(e.target.value)} placeholder="Optional note" />
                      </label>
                      <label className="wide">
                        <span>Upload Supporting File (max 15 MB)</span>
                        <input
                          type="file"
                          disabled={busy}
                          accept=".pdf,.dwg,.dxf,.xlsx,.xls,.csv,.doc,.docx,.png,.jpg,.jpeg"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) void handleUploadDoc(f);
                            e.target.value = '';
                          }}
                        />
                      </label>
                    </div>
                  </div>
                  )}
                  {detail.documents.length === 0 ? (
                    <div className="ind-empty">No documents uploaded yet.</div>
                  ) : (
                    detail.documents.map((d) => (
                      <div key={d.document_id} className="ind-doc-row">
                        <div>
                          <strong>{d.file_name}</strong>
                          <div className="ind-row-sub">{d.category.replaceAll('_', ' ')} · {formatBytes(d.size_bytes)} · Uploaded by {d.uploaded_by_name || 'User'}</div>
                        </div>
                        <a className="ws-action-btn" href={canDownload(d.document_id)} target="_blank" rel="noreferrer">
                          Download
                        </a>
                      </div>
                    ))
                  )}
                </div>
              )}

              {tab === 'approvals' && (
                detail.approvals.length === 0 ? (
                  <div className="ind-empty">No approval stages created yet. Submit the indent or assign approvers to begin review.</div>
                ) : (
                  <div className="ind-inline-cards">
                    {detail.approvals.map((ap) => (
                      <div key={ap.approval_id} className="ind-doc-row">
                        <div>
                          <strong>{stageLabel(ap.stage)}</strong> <span className="ind-row-sub">· Rev {ap.revision ?? 1} · Seq {ap.sequence_order ?? 1}</span>
                          <div className="ind-row-sub">
                            {ap.approver_name ? `Approver: ${ap.approver_name} (${ap.approver_role?.replaceAll('_', ' ')})` : 'Role-based pool'}
                            {ap.decided_at ? ` · Decided ${formatDate(ap.decided_at)}` : ''}
                          </div>
                          {ap.remarks && <div style={{ fontSize: 12.5, marginTop: 4, color: '#334155' }}>“{ap.remarks}”</div>}
                        </div>
                        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                          <span className={`ind-badge ind-status-${ap.decision === 'APPROVED' ? 'APPROVED' : ap.decision === 'REJECTED' ? 'REJECTED' : ap.decision === 'RETURNED' ? 'RETURNED' : 'TECHNICAL_REVIEW'}`}>
                            {ap.decision}
                          </span>
                          {ap.decision === 'PENDING' && ['SUBMITTED', 'TECHNICAL_REVIEW', 'FINANCIAL_REVIEW', 'FINAL_APPROVAL'].includes(ind.status) && (
                            <>
                              <button type="button" className="ws-action-btn success" onClick={() => { setDecisionModal({ approval: ap, mode: 'approve' }); setRemarks(''); }}>Approve</button>
                              <button type="button" className="ws-action-btn" onClick={() => { setDecisionModal({ approval: ap, mode: 'return' }); setRemarks(''); }}>Return</button>
                              <button type="button" className="ws-action-btn danger" onClick={() => { setDecisionModal({ approval: ap, mode: 'reject' }); setRemarks(''); }}>Reject</button>
                            </>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )
              )}

              {tab === 'timeline' && (
                detail.audit_logs.length === 0 ? (
                  <div className="ind-empty">No timeline events yet.</div>
                ) : (
                  <div className="ind-timeline">
                    {detail.audit_logs.map((ev) => (
                      <div key={ev.log_id} className="ind-tl-item">
                        <span className="ind-tl-dot" />
                        <div className="ind-tl-body">
                          <strong>{ev.action.replaceAll('.', ' ').replaceAll('_', ' ')}</strong>
                          <span> · {ev.actor_name || 'System'} ({(ev.actor_role || 'system').replaceAll('_', ' ')})</span>
                          <small>
                            {ev.previous_status && ev.new_status ? `${STATUS_LABELS[ev.previous_status] ?? ev.previous_status} → ${STATUS_LABELS[ev.new_status] ?? ev.new_status} · ` : ''}
                            {formatDate(ev.created_at)}
                          </small>
                        </div>
                      </div>
                    ))}
                  </div>
                )
              )}

              {tab === 'rfqs' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                  {ind.status === 'APPROVED' && (
                    <div className="ind-section">
                      <h3>Generate RFQ &amp; Run AI Manufacturer Matching</h3>
                      <div className="ws-form-grid">
                        <label className="wide"><span>RFQ Title</span><input value={rfqTitle} onChange={(e) => setRfqTitle(e.target.value)} /></label>
                        <label><span>Response Due Date</span><input type="date" value={rfqDue} onChange={(e) => setRfqDue(e.target.value)} /></label>
                        <label><span>Auto-invite Top AI Matched Vendors</span><input type="number" min="0" max="10" value={autoInviteTop} onChange={(e) => setAutoInviteTop(e.target.value)} /></label>
                      </div>
                      <div>
                        <button type="button" className="company-primary" disabled={busy} onClick={() => void handleGenerateRfq()}>
                          {busy ? 'Generating…' : 'Generate RFQ & Run AI Match'}
                        </button>
                      </div>
                    </div>
                  )}

                  {matchPreview.length > 0 && (
                    <div className="ind-section">
                      <h3>AI Matched Manufacturers (Advisory Ranking)</h3>
                      {matchPreview.map((m) => (
                        <div key={m.vendor_id} className="ind-doc-row">
                          <div><strong>{m.company_name}</strong><div className="ind-row-sub">{m.vendor_id} · {m.state || 'India'}</div></div>
                          <span className="ind-badge ind-status-RFQ_CREATED">Score: {m.score}/100</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {detail.rfqs.length === 0 ? (
                    <div className="ind-empty">
                      {ind.status === 'APPROVED'
                        ? 'Ready! Click “Generate RFQ & Run AI Match” above to launch sourcing.'
                        : 'An RFQ can be generated only after all mandatory approvals are complete (APPROVED).'}
                    </div>
                  ) : (
                    detail.rfqs.map((r) => (
                      <div key={r.rfq_id} className="ind-doc-row">
                        <div>
                          <strong>{r.rfq_id} — {r.title}</strong>
                          <div className="ind-row-sub">
                            Invited: {r.invitations?.length ?? 0} vendor(s) · Quotes: {r.responses?.length ?? 0} · Due {formatDate(r.due_date)}
                          </div>
                        </div>
                        <span className="ind-badge ind-status-RFQ_CREATED">{r.status.toUpperCase()}</span>
                      </div>
                    ))
                  )}
                </div>
              )}

              {tab === 'manufacturing' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                  <div className="ind-section">
                    <h3>Work Orders / Purchase Orders ({mfg?.work_orders.length ?? 0})</h3>
                    {(mfg?.work_orders ?? []).length === 0 ? (
                      <p className="ws-muted" style={{ margin: 0 }}>No work order issued yet for this indent.</p>
                    ) : (
                      mfg!.work_orders.map((wo) => (
                        <div key={wo.order_id} className="ind-doc-row">
                          <div><strong>{wo.order_id} — {wo.title}</strong><div className="ind-row-sub">{formatPaise(wo.amount_paise)} · Due {formatDate(wo.delivery_due_date)}</div></div>
                          <span className="ind-badge ind-status-APPROVED">{wo.status.toUpperCase()}</span>
                        </div>
                      ))
                    )}
                  </div>
                  <div className="ind-section">
                    <h3>Manufacturing Projects ({mfg?.projects.length ?? 0})</h3>
                    {(mfg?.projects ?? []).length === 0 ? (
                      <p className="ws-muted" style={{ margin: 0 }}>No active manufacturing project linked yet.</p>
                    ) : (
                      mfg!.projects.map((p) => (
                        <div key={p.project_id} className="ind-doc-row">
                          <div><strong>{p.project_id} — {p.title}</strong><div className="ind-row-sub">Progress: {p.progress ?? 0}% · Vendor: {p.vendor_id || 'TBD'}</div></div>
                          <span className="ind-badge ind-status-TECHNICAL_REVIEW">{p.status.toUpperCase()}</span>
                        </div>
                      ))
                    )}
                  </div>
                  <div className="ind-section">
                    <h3>Quality Inspections ({mfg?.inspections.length ?? 0})</h3>
                    {(mfg?.inspections ?? []).length === 0 ? (
                      <p className="ws-muted" style={{ margin: 0 }}>No inspections recorded yet.</p>
                    ) : (
                      mfg!.inspections.map((ins) => (
                        <div key={ins.inspection_id} className="ind-doc-row">
                          <div><strong>{ins.inspection_id} — {ins.title}</strong><div className="ind-row-sub">Scheduled {formatDate(ins.scheduled_date)} · Result: {ins.result || 'Pending'}</div></div>
                          <span className="ind-badge ind-status-FINANCIAL_REVIEW">{ins.status.toUpperCase()}</span>
                        </div>
                      ))
                    )}
                  </div>
                  <div className="ind-section">
                    <h3>Deliveries ({mfg?.deliveries.length ?? 0})</h3>
                    {(mfg?.deliveries ?? []).length === 0 ? (
                      <p className="ws-muted" style={{ margin: 0 }}>No batch deliveries recorded yet.</p>
                    ) : (
                      mfg!.deliveries.map((dlv) => (
                        <div key={dlv.delivery_id} className="ind-doc-row">
                          <div><strong>{dlv.batch_number} ({dlv.quantity} {dlv.unit || 'units'})</strong><div className="ind-row-sub">{dlv.carrier || 'Carrier TBD'} · {dlv.tracking_ref || '—'}</div></div>
                          <span className="ind-badge ind-status-RFQ_CREATED">{dlv.status.toUpperCase()}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>

      {showAssign && (
        <div className="ind-modal-backdrop" style={{ zIndex: 100 }} onClick={() => setShowAssign(false)}>
          <div className="ind-modal narrow" onClick={(e) => e.stopPropagation()}>
            <div className="ind-modal-head">
              <h2>Assign Approval Authorities</h2>
              <button type="button" className="ind-modal-close" onClick={() => setShowAssign(false)}>×</button>
            </div>
            <div className="ind-modal-body">
              <div className="ws-form-grid">
                <label className="wide">
                  <span>Workflow Mode</span>
                  <select value={assignMode} onChange={(e) => setAssignMode(e.target.value as 'sequential' | 'parallel' | 'hybrid')}>
                    <option value="sequential">Sequential</option>
                    <option value="parallel">Parallel</option>
                    <option value="hybrid">Hybrid (Tech &amp; Fin parallel → Final)</option>
                  </select>
                </label>
                <label className="wide">
                  <span>Stage 1 — Technical Review</span>
                  <select value={techApprover} onChange={(e) => setTechApprover(e.target.value)}>
                    <option value="">— Role pool default —</option>
                    {approvers.map((a) => <option key={a.user_id} value={a.user_id}>{a.full_name} ({a.account_type.replaceAll('_', ' ')})</option>)}
                  </select>
                </label>
                <label className="wide">
                  <span>Stage 2 — Financial Review</span>
                  <select value={finApprover} onChange={(e) => setFinApprover(e.target.value)}>
                    <option value="">— Role pool default —</option>
                    {approvers.map((a) => <option key={a.user_id} value={a.user_id}>{a.full_name} ({a.account_type.replaceAll('_', ' ')})</option>)}
                  </select>
                </label>
                <label className="wide">
                  <span>Stage 3 — Final Authority</span>
                  <select value={finalApprover} onChange={(e) => setFinalApprover(e.target.value)}>
                    <option value="">— Role pool default —</option>
                    {approvers.map((a) => <option key={a.user_id} value={a.user_id}>{a.full_name} ({a.account_type.replaceAll('_', ' ')})</option>)}
                  </select>
                </label>
              </div>
              <small className="ws-muted">Signed-in user: {user.full_name}. Self-approval is blocked unless enabled by Principal policy.</small>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button type="button" className="company-secondary" onClick={() => setShowAssign(false)}>Cancel</button>
                <button type="button" className="company-primary" disabled={busy} onClick={() => void submitAssign()}>Save Assignments</button>
              </div>
            </div>
          </div>
        </div>
      )}

      {decisionModal && (
        <div className="ind-modal-backdrop" style={{ zIndex: 105 }} onClick={() => setDecisionModal(null)}>
          <div className="ind-modal narrow" onClick={(e) => e.stopPropagation()}>
            <div className="ind-modal-head">
              <h2>{decisionModal.mode.toUpperCase()} — {stageLabel(decisionModal.approval.stage)}</h2>
              <button type="button" className="ind-modal-close" onClick={() => setDecisionModal(null)}>×</button>
            </div>
            <div className="ind-modal-body">
              <textarea
                rows={4}
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
                placeholder="Enter review remarks…"
                style={{ border: '1px solid #cbd5e1', borderRadius: 10, padding: 10, fontFamily: 'inherit', fontSize: 13 }}
              />
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <button type="button" className="company-secondary" onClick={() => setDecisionModal(null)}>Cancel</button>
                <button type="button" className="company-primary" disabled={busy} onClick={() => void submitDecision()}>Confirm</button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
