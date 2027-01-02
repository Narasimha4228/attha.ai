import { useCallback, useEffect, useState } from 'react';
import { api, formatDate, formatPaise } from '../../api';
import type { AuthUser } from '../../types';
import { STATUS_LABELS, type IndentViewId } from './types';
import { useIndentLiveSync } from './useIndentLiveSync';

type DashboardSection = {
  id: string;
  title: string;
  items: Record<string, unknown>[];
};

type RoleDashResponse = {
  dashboard: string;
  stats: Record<string, number>;
  sections: DashboardSection[];
  recent_activity: { log_id: string; action: string; actor_name?: string; new_status?: string; created_at?: string }[];
};

const DASH_TITLES: Record<string, { title: string; desc: string }> = {
  'indent-creator': {
    title: 'Indent Creator Dashboard',
    desc: 'Track every indent you raised through Technical, Financial, Final Approval, RFQ and delivery.',
  },
  'technical-head': {
    title: 'Technical Head Dashboard',
    desc: 'Review engineering drawings, BOQ specs, and approve or return submitted indents.',
  },
  'finance-head': {
    title: 'Finance Head Dashboard',
    desc: 'Verify budget allocation, BOQ costing, and approve financial review stages.',
  },
  'final-approver': {
    title: 'Final Approver Dashboard',
    desc: 'Review completed technical & financial histories and grant final procurement authority.',
  },
  'procurement-officer': {
    title: 'Procurement Officer Dashboard',
    desc: 'Convert finally approved indents into linked RFQs and invite qualified manufacturers.',
  },
  manufacturer: {
    title: 'Manufacturer Opportunity Dashboard',
    desc: 'View published RFQs and invited manufacturing requirements (internal Principal approvals hidden).',
  },
  'platform-operations': {
    title: 'Attha.ai Operations Dashboard',
    desc: 'Live operational visibility across every shared indent stage and exception.',
  },
};

export default function RoleDashboardView({
  user,
  onNavigate,
  onOpenIndent,
  onNotify,
}: {
  user: AuthUser;
  onNavigate: (view: IndentViewId) => void;
  onOpenIndent: (indentId: string, initialTab?: string) => void;
  onNotify: (msg: string, type: 'success' | 'error' | 'info') => void;
}) {
  const isAdmin = user.account_type === 'administrator' || (user.roles ?? []).includes('administrator');
  const canCreate = ['buyer', 'facilitation_centre', 'administrator'].includes(user.account_type);
  const [selectedDash, setSelectedDash] = useState('auto');
  const [data, setData] = useState<RoleDashResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError('');
    try {
      const res = await api.get<RoleDashResponse>(`/api/v1/dashboard/${selectedDash}`);
      setData(res.data);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to load role dashboard.');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [selectedDash]);

  useEffect(() => {
    void load(false);
  }, [load]);

  const { wsConnected } = useIndentLiveSync((ev) => {
    void load(true);
    if (ev?.event && ev.indent_number) {
      onNotify(`Live update: ${ev.indent_number} → ${ev.event.replace('indent.', '').replaceAll('_', ' ')}`, 'info');
    }
  }, 20000);

  const meta = DASH_TITLES[data?.dashboard ?? 'indent-creator'] ?? DASH_TITLES['indent-creator'];

  return (
    <div className="ind-wrap">
      <div className="ws-welcome">
        <div>
          <span className="ws-eyebrow">
            SHARED WORKFLOW · {user.account_type.replaceAll('_', ' ').toUpperCase()}
          </span>
          <h1>{meta.title}</h1>
          <p>{meta.desc}</p>
        </div>
        <div className="ws-welcome-actions">
          <span className={`ws-health-pill ${wsConnected ? 'ok' : 'warn'}`}>
            ● {wsConnected ? 'Live sync active' : 'Auto-refresh (20s)'}
          </span>
          <button type="button" className="company-secondary" onClick={() => void load(false)} disabled={loading}>
            ↻ Refresh
          </button>
          {canCreate && (
            <button type="button" className="company-primary" onClick={() => onNavigate('indents-new')}>
              ＋ Raise New Indent
            </button>
          )}
        </div>
      </div>

      {isAdmin && (
        <div className="ws-phase-tabs">
          {[
            ['auto', 'Ops (Default)'],
            ['indent-creator', 'Indent Creator'],
            ['technical-head', 'Technical Head'],
            ['finance-head', 'Finance Head'],
            ['final-approver', 'Final Approver'],
            ['procurement-officer', 'Procurement Officer'],
            ['manufacturer', 'Manufacturer'],
          ].map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              className={selectedDash === k ? 'active' : ''}
              onClick={() => setSelectedDash(k)}
            >
              {lbl}
            </button>
          ))}
        </div>
      )}

      {error && <div className="company-error">{error}</div>}

      <section className="ws-kpi-grid">
        {Object.entries(data?.stats ?? {}).map(([k, v]) => (
          <div key={k} className="ws-kpi-card" style={{ cursor: 'default' }}>
            <span>{k.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase())}</span>
            <strong className="ws-accent-teal">{loading ? '…' : v.toLocaleString('en-IN')}</strong>
            <small>Live shared count</small>
          </div>
        ))}
      </section>

      {loading ? (
        <div className="ws-card">
          <div className="ind-skeleton" style={{ height: 140 }} />
        </div>
      ) : (
        (data?.sections ?? []).map((sec) => (
          <section key={sec.id} className="ws-card">
            <div className="ws-card-head">
              <div>
                <span className="ws-eyebrow">LIVE QUEUE</span>
                <h2>{sec.title} ({sec.items.length})</h2>
              </div>
            </div>
            {sec.items.length === 0 ? (
              <div className="ind-empty">
                <strong>No records in this queue right now</strong>
                Updates automatically as indents move through the shared workflow.
              </div>
            ) : (
              <div className="ind-table-scroll">
                <table className="ind-table" style={{ minWidth: 680 }}>
                  <thead>
                    <tr>
                      <th>Indent / RFQ</th>
                      <th>Title</th>
                      <th>Stage / Status</th>
                      <th>Responsible Role</th>
                      <th>Budget / Due</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sec.items.map((row, idx) => {
                      const indentId = String(row.indent_id ?? '');
                      const status = String(row.status ?? '');
                      const budgetVal = row.estimated_budget_paise;
                      return (
                        <tr key={String(row.rfq_id ?? row.indent_id ?? idx)}>
                          <td>
                            <strong>{String(row.indent_number ?? row.rfq_id ?? '—')}</strong>
                            {row.rfq_id ? <div className="ind-row-sub">RFQ: {String(row.rfq_id)}</div> : null}
                          </td>
                          <td>
                            <span className="ind-row-title">{String(row.title ?? '—')}</span>
                            <span className="ind-row-sub">{String(row.department ?? row.category ?? '')}</span>
                          </td>
                          <td>
                            <span className={`ind-badge ind-status-${status}`}>
                              {STATUS_LABELS[status] ?? status}
                            </span>
                          </td>
                          <td>{String(row.current_approver_role ?? '—')}</td>
                          <td>
                            {budgetVal !== undefined
                              ? formatPaise(budgetVal)
                              : formatDate(row.due_date ?? row.required_delivery_date)}
                          </td>
                          <td>
                            {indentId ? (
                              <button
                                type="button"
                                className="ws-action-btn primary"
                                onClick={() => onOpenIndent(indentId, status === 'APPROVED' ? 'rfqs' : undefined)}
                              >
                                {status === 'APPROVED' && data?.dashboard === 'procurement-officer'
                                  ? 'Create RFQ'
                                  : 'Open Indent'}
                              </button>
                            ) : (
                              '—'
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        ))
      )}

      {(data?.recent_activity ?? []).length > 0 && (
        <section className="ws-card">
          <div className="ws-card-head">
            <div>
              <span className="ws-eyebrow">SYNCHRONISED AUDIT LOG</span>
              <h2>Recent Shared Activity</h2>
            </div>
          </div>
          <div className="ind-timeline">
            {data!.recent_activity.map((ev) => (
              <div key={ev.log_id} className="ind-tl-item">
                <span className="ind-tl-dot" />
                <div className="ind-tl-body">
                  <strong>{ev.action.replaceAll('.', ' ').replaceAll('_', ' ')}</strong>
                  <span> · {ev.actor_name || 'User'}</span>
                  <small>
                    {ev.new_status ? `Status → ${STATUS_LABELS[ev.new_status] ?? ev.new_status} · ` : ''}
                    {formatDate(ev.created_at)}
                  </small>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
