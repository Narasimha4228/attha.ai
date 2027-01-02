import { useCallback, useEffect, useState } from 'react';
import { api, formatDate, formatPaise } from '../../api';
import {
  INDENT_CATEGORIES,
  STATUS_LABELS,
  WORKFLOW_STEPS,
  categoryLabel,
  type IndentRecord,
  type IndentViewId,
} from './types';

function stepIndexFor(status: string): number {
  if (status === 'DRAFT' || status === 'RETURNED') return 0;
  if (status === 'SUBMITTED' || status === 'TECHNICAL_REVIEW') return 1;
  if (status === 'FINANCIAL_REVIEW') return 2;
  if (status === 'FINAL_APPROVAL') return 3;
  if (status === 'APPROVED') return 4;
  if (status === 'RFQ_CREATED') return 5;
  return -1;
}

export default function IndentListView({
  title,
  subtitle,
  canCreate,
  defaultStatusFilter,
  showTrackingBars,
  onNavigate,
  onOpenIndent,
  onEditIndent,
  onNotify,
}: {
  title: string;
  subtitle: string;
  canCreate: boolean;
  defaultStatusFilter?: string;
  showTrackingBars?: boolean;
  onNavigate: (view: IndentViewId) => void;
  onOpenIndent: (indentId: string, initialTab?: string) => void;
  onEditIndent: (indentId: string) => void;
  onNotify: (msg: string, type: 'success' | 'error' | 'info') => void;
}) {
  const [rows, setRows] = useState<IndentRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const limit = 10;
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState(defaultStatusFilter ?? '');
  const [priority, setPriority] = useState('');
  const [category, setCategory] = useState('');
  const [sortBy, setSortBy] = useState('created_at');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [deletingId, setDeletingId] = useState<string | null>(null);

  useEffect(() => {
    setStatusFilter(defaultStatusFilter ?? '');
    setPage(1);
  }, [defaultStatusFilter]);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const qs = new URLSearchParams({
        page: String(page),
        limit: String(limit),
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      if (statusFilter) qs.set('status', statusFilter);
      if (priority) qs.set('priority', priority);
      if (category) qs.set('category', category);
      if (search.trim()) qs.set('search', search.trim());
      const res = await api.get<IndentRecord[]>(`/api/v1/indents?${qs.toString()}`);
      setRows(Array.isArray(res.data) ? res.data : []);
      setTotal(res.meta?.total ?? 0);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to load indents.');
    } finally {
      setLoading(false);
    }
  }, [page, limit, sortBy, sortDir, statusFilter, priority, category, search]);

  useEffect(() => {
    void load();
  }, [load]);

  function toggleSort(col: string) {
    if (sortBy === col) setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    else {
      setSortBy(col);
      setSortDir('desc');
    }
  }

  async function confirmDelete(ind: IndentRecord) {
    if (!window.confirm(`Delete draft indent ${ind.indent_number}? This cannot be undone.`)) return;
    setDeletingId(ind.indent_id);
    try {
      await api.delete(`/api/v1/indents/${ind.indent_id}`);
      onNotify(`Draft indent ${ind.indent_number} deleted.`, 'info');
      void load();
    } catch (reason) {
      onNotify(reason instanceof Error ? reason.message : 'Could not delete indent.', 'error');
    } finally {
      setDeletingId(null);
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / limit));

  return (
    <div className="ind-wrap">
      <div className="ws-welcome">
        <div>
          <span className="ws-eyebrow">INDENT MANAGEMENT</span>
          <h1>{title}</h1>
          <p>{subtitle}</p>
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

      <section className="ws-card">
        <div className="ind-filters">
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by indent no., title, department, project…"
          />
          {!defaultStatusFilter && (
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Statuses</option>
              {Object.entries(STATUS_LABELS).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </select>
          )}
          <select
            value={priority}
            onChange={(e) => {
              setPriority(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Priorities</option>
            <option value="normal">Normal</option>
            <option value="urgent">Urgent</option>
            <option value="critical">Critical</option>
          </select>
          <select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Categories</option>
            {INDENT_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>{c.label}</option>
            ))}
          </select>
        </div>

        {error && <div className="company-error">{error}</div>}

        {loading ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div className="ind-skeleton" />
            <div className="ind-skeleton" />
            <div className="ind-skeleton" />
          </div>
        ) : rows.length === 0 ? (
          <div className="ind-empty">
            <strong>No matching indents found</strong>
            Try adjusting your filters or raise a new indent.
          </div>
        ) : showTrackingBars ? (
          <div className="ind-inline-cards">
            {rows.map((ind) => {
              const activeIdx = stepIndexFor(ind.status);
              const isHalted = ind.status === 'REJECTED' || ind.status === 'CANCELLED';
              return (
                <div key={ind.indent_id} className="ind-section">
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
                    <div>
                      <strong>{ind.indent_number}</strong> — {ind.title}
                      <div className="ind-row-sub">
                        {ind.department} · {categoryLabel(ind.category)} · {formatPaise(ind.estimated_budget_paise)}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                      <span className={`ind-badge ind-status-${ind.status}`}>
                        {STATUS_LABELS[ind.status] ?? ind.status}
                      </span>
                      <button type="button" className="ws-action-btn" onClick={() => onOpenIndent(ind.indent_id, 'timeline')}>
                        View Timeline
                      </button>
                    </div>
                  </div>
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
                </div>
              );
            })}
          </div>
        ) : (
          <div className="ind-table-scroll">
            <table className="ind-table">
              <thead>
                <tr>
                  <th className="sortable" onClick={() => toggleSort('indent_number')}>Indent No. {sortBy === 'indent_number' ? (sortDir === 'asc' ? '↑' : '↓') : ''}</th>
                  <th>Indent Title</th>
                  <th>Project / Cost Centre</th>
                  <th>Department</th>
                  <th className="sortable" onClick={() => toggleSort('priority')}>Priority</th>
                  <th className="sortable" onClick={() => toggleSort('estimated_budget_paise')}>Est. Budget</th>
                  <th className="sortable" onClick={() => toggleSort('created_at')}>Created</th>
                  <th className="sortable" onClick={() => toggleSort('required_delivery_date')}>Delivery Date</th>
                  <th className="sortable" onClick={() => toggleSort('status')}>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((ind) => (
                  <tr key={ind.indent_id}>
                    <td><strong>{ind.indent_number}</strong></td>
                    <td>
                      <span className="ind-row-title">{ind.title}</span>
                      <span className="ind-row-sub">{categoryLabel(ind.category)} · {ind.boq_item_count ?? 0} BOQ</span>
                    </td>
                    <td>{ind.project_title || ind.project_cost_centre || '—'}</td>
                    <td>{ind.department}</td>
                    <td>
                      <span className={`ind-badge ind-priority-${ind.priority}`}>
                        {ind.priority.toUpperCase()}
                      </span>
                    </td>
                    <td><strong>{formatPaise(ind.estimated_budget_paise)}</strong></td>
                    <td>{formatDate(ind.created_at)}</td>
                    <td>{formatDate(ind.required_delivery_date)}</td>
                    <td>
                      <span className={`ind-badge ind-status-${ind.status}`}>
                        {STATUS_LABELS[ind.status] ?? ind.status}
                      </span>
                    </td>
                    <td>
                      <div className="ind-actions-cell">
                        <button type="button" className="ws-action-btn" onClick={() => onOpenIndent(ind.indent_id)}>
                          View
                        </button>
                        {(ind.status === 'DRAFT' || ind.status === 'RETURNED') && (
                          <button type="button" className="ws-action-btn" onClick={() => onEditIndent(ind.indent_id)}>
                            Edit
                          </button>
                        )}
                        {ind.status === 'DRAFT' && (
                          <button
                            type="button"
                            className="ws-action-btn danger"
                            disabled={deletingId === ind.indent_id}
                            onClick={() => void confirmDelete(ind)}
                          >
                            Delete
                          </button>
                        )}
                        {ind.status === 'APPROVED' && (
                          <button
                            type="button"
                            className="ws-action-btn primary"
                            onClick={() => onOpenIndent(ind.indent_id, 'rfqs')}
                          >
                            Generate RFQ
                          </button>
                        )}
                        <button type="button" className="ws-action-btn" onClick={() => onOpenIndent(ind.indent_id, 'timeline')}>
                          Track
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="ind-pagination">
          <span>Showing {rows.length} of {total} indent(s)</span>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <button type="button" className="company-secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              ← Prev
            </button>
            <span>Page {page} / {totalPages}</span>
            <button type="button" className="company-secondary" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
              Next →
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
