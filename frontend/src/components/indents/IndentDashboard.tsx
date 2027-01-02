import { useCallback, useEffect, useState } from 'react';
import { api, formatDate, formatPaise } from '../../api';
import { STATUS_COLORS, STATUS_LABELS, type IndentSummaryPayload, type IndentViewId } from './types';

export default function IndentDashboard({
  canCreate,
  onNavigate,
  onOpenIndent,
}: {
  canCreate: boolean;
  onNavigate: (view: IndentViewId) => void;
  onOpenIndent: (indentId: string) => void;
}) {
  const [data, setData] = useState<IndentSummaryPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get<IndentSummaryPayload>('/api/v1/indents/summary');
      setData(res.data);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to load indent dashboard.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const kpis = data?.kpis;
  const maxDist = Math.max(1, ...(data?.status_distribution.map((s) => s.count) ?? [1]));
  const maxMonth = Math.max(1, ...(data?.monthly_trend.map((m) => m.count) ?? [1]));

  return (
    <div className="ind-wrap">
      <div className="ws-welcome">
        <div>
          <span className="ws-eyebrow">PRINCIPAL INDENT MANAGEMENT</span>
          <h1>Indent Dashboard</h1>
          <p>Initiate procurement requirements, track multi-stage approvals, and launch RFQs &amp; AI matching.</p>
        </div>
        <div className="ws-welcome-actions">
          <button type="button" className="company-secondary" onClick={() => void load()} disabled={loading}>
            ↻ Refresh
          </button>
          {canCreate && (
            <button type="button" className="company-primary" onClick={() => onNavigate('indents-new')}>
              ＋ Raise New Indent
            </button>
          )}
        </div>
      </div>

      {error && <div className="company-error">{error}</div>}

      <section className="ws-kpi-grid">
        {[
          { label: 'Total Indents', value: kpis?.total_indents ?? 0, accent: 'blue', target: 'indents-all' as IndentViewId },
          { label: 'Draft Indents', value: kpis?.draft_indents ?? 0, accent: 'teal', target: 'indents-drafts' as IndentViewId },
          { label: 'Pending Approvals', value: kpis?.pending_approvals ?? 0, accent: 'orange', target: 'indents-pending' as IndentViewId },
          { label: 'Approved Indents', value: kpis?.approved_indents ?? 0, accent: 'green', target: 'indents-approved' as IndentViewId },
          { label: 'Rejected / Returned', value: kpis?.rejected_indents ?? 0, accent: 'rose', target: 'indents-rejected' as IndentViewId },
          { label: 'RFQs Generated', value: kpis?.rfqs_generated ?? 0, accent: 'purple', target: 'indents-tracking' as IndentViewId },
        ].map((card) => (
          <button key={card.label} type="button" className="ws-kpi-card" onClick={() => onNavigate(card.target)}>
            <span>{card.label}</span>
            <strong className={`ws-accent-${card.accent}`}>{loading ? '…' : card.value.toLocaleString('en-IN')}</strong>
            <small>View list →</small>
          </button>
        ))}
      </section>

      <div className="ind-charts-grid">
        <section className="ind-chart-card">
          <h3>Indent Status Distribution</h3>
          {loading ? (
            <div className="ind-skeleton" style={{ height: 120 }} />
          ) : (data?.status_distribution ?? []).length === 0 ? (
            <div className="ind-empty">
              <strong>No indents yet</strong>
              Click “Raise New Indent” to create your first procurement requirement.
            </div>
          ) : (
            <div className="ind-dist-list">
              {data!.status_distribution.map((row) => (
                <div key={row.status} className="ind-dist-row">
                  <div className="ind-dist-meta">
                    <span>{STATUS_LABELS[row.status] ?? row.status}</span>
                    <strong>{row.count}</strong>
                  </div>
                  <div className="ind-dist-track">
                    <div
                      className="ind-dist-fill"
                      style={{
                        width: `${Math.max(4, Math.round((row.count / maxDist) * 100))}%`,
                        background: STATUS_COLORS[row.status] ?? '#0d9488',
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="ind-chart-card">
          <h3>Monthly Indent Creation Trend (Last 6 Months)</h3>
          {loading ? (
            <div className="ind-skeleton" style={{ height: 160 }} />
          ) : (
            <>
              <div className="ind-bars">
                {(data?.monthly_trend ?? []).map((m) => (
                  <div key={m.month} className="ind-bar-col">
                    <span className="ind-bar-val">{m.count}</span>
                    <div
                      className="ind-bar"
                      style={{ height: `${m.count === 0 ? 4 : Math.max(12, Math.round((m.count / maxMonth) * 120))}px` }}
                      title={`${m.label}: ${m.count} indent(s)`}
                    />
                    <span className="ind-bar-label">{m.label}</span>
                  </div>
                ))}
              </div>
              <small className="ws-muted">
                Total estimated value across visible indents: <strong>{formatPaise(kpis?.total_budget_paise ?? 0)}</strong>
              </small>
            </>
          )}
        </section>
      </div>

      <div className="ind-dash-bottom">
        <section className="ws-card">
          <div className="ws-card-head">
            <div>
              <span className="ws-eyebrow">RECENT</span>
              <h2>Recent Indents</h2>
            </div>
            <button type="button" className="company-secondary" onClick={() => onNavigate('indents-all')}>
              View all →
            </button>
          </div>
          {loading ? (
            <div className="ind-skeleton" style={{ height: 120 }} />
          ) : (data?.recent_indents ?? []).length === 0 ? (
            <div className="ind-empty">
              <strong>No indents recorded yet</strong>
              Start by raising a new indent for materials, job work, or collaborative manufacturing.
            </div>
          ) : (
            <div className="ind-table-scroll">
              <table className="ind-table" style={{ minWidth: 560 }}>
                <thead>
                  <tr>
                    <th>Indent No.</th>
                    <th>Title</th>
                    <th>Budget</th>
                    <th>Status</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {data!.recent_indents.map((ind) => (
                    <tr key={ind.indent_id} style={{ cursor: 'pointer' }} onClick={() => onOpenIndent(ind.indent_id)}>
                      <td><strong>{ind.indent_number}</strong></td>
                      <td>
                        <span className="ind-row-title">{ind.title}</span>
                        <span className="ind-row-sub">{ind.department}</span>
                      </td>
                      <td>{formatPaise(ind.estimated_budget_paise)}</td>
                      <td>
                        <span className={`ind-badge ind-status-${ind.status}`}>
                          {STATUS_LABELS[ind.status] ?? ind.status}
                        </span>
                      </td>
                      <td>{formatDate(ind.created_at)}</td>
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
              <span className="ws-eyebrow">AUDIT TRAIL</span>
              <h2>Recent Activity</h2>
            </div>
          </div>
          {loading ? (
            <div className="ind-skeleton" style={{ height: 120 }} />
          ) : (data?.recent_activity ?? []).length === 0 ? (
            <div className="ind-empty">No recent activity yet.</div>
          ) : (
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
          )}
        </section>
      </div>
    </div>
  );
}
