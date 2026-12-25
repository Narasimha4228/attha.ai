import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { api, formatDate, formatPaise } from '../api';
import type { ExtraTabDef, FormFieldDef, ModuleDefinition, RowActionDef } from '../types';

function buildPayload(fields: FormFieldDef[], values: Record<string, string>): { payload?: Record<string, unknown>; error?: string } {
  const payload: Record<string, unknown> = {};
  for (const f of fields) {
    const raw = (values[f.key] ?? '').trim();
    if (!raw) {
      if (f.required) return { error: `${f.label} is required.` };
      continue;
    }
    if (f.type === 'number') {
      const n = Number(raw);
      if (!Number.isFinite(n)) return { error: `${f.label} must be a valid number.` };
      payload[f.key] = n;
    } else if (f.type === 'paise') {
      const n = Number(raw);
      if (!Number.isFinite(n) || n < 0) return { error: `${f.label} must be a valid INR amount.` };
      payload[f.key] = Math.round(n * 100);
    } else if (f.type === 'csv') {
      payload[f.key] = raw.split(',').map((s) => s.trim()).filter(Boolean);
    } else if (f.type === 'datetime') {
      const d = new Date(raw);
      if (Number.isNaN(d.getTime())) return { error: `${f.label} must be a valid date/time.` };
      payload[f.key] = d.toISOString();
    } else if (f.type === 'boolean') {
      payload[f.key] = raw === 'true';
    } else {
      payload[f.key] = raw;
    }
  }
  return { payload };
}

function defaultsFor(fields?: FormFieldDef[]): Record<string, string> {
  const defaults: Record<string, string> = {};
  for (const f of fields ?? []) {
    if (f.defaultValue !== undefined) defaults[f.key] = f.defaultValue;
  }
  return defaults;
}

function humanLabel(key: string): string {
  return key
    .replace(/_paise$/, '')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatCell(key: string, value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  if (key.endsWith('_paise')) return formatPaise(value);
  if (key.endsWith('_at') || key.endsWith('_date') || key === 'bid_deadline' || key === 'targetDate') return formatDate(value);
  if (Array.isArray(value)) {
    if (value.length === 0) return 'None';
    if (value.every((v) => typeof v !== 'object' || v === null)) return value.join(', ');
    return `${value.length} item(s)`;
  }
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>).slice(0, 6);
    if (entries.length === 0) return '—';
    return entries.map(([k, v]) => `${humanLabel(k)}: ${formatCell(k, v)}`).join(' · ');
  }
  return String(value).replaceAll('_', ' ');
}

function DetailsView({ data }: { data: Record<string, unknown> }) {
  const entries = Object.entries(data).filter(([k, v]) => k !== 'owner_id' && v !== null && v !== undefined && v !== '');
  if (entries.length === 0) return <p className="ws-muted">No additional details available.</p>;
  return (
    <div className="ws-details-grid">
      {entries.map(([key, value]) => {
        const isComplex = (typeof value === 'object' && !Array.isArray(value)) || (Array.isArray(value) && value.some((v) => typeof v === 'object' && v !== null));
        if (isComplex) {
          return (
            <div key={key} className="ws-detail-item wide">
              <span className="ws-detail-label">{humanLabel(key)}</span>
              {Array.isArray(value) ? (
                <div className="ws-nested-list">
                  {value.map((item, idx) => (
                    <div key={idx} className="ws-nested-card">
                      {typeof item === 'object' && item !== null ? (
                        <DetailsView data={item as Record<string, unknown>} />
                      ) : (
                        <span>{String(item)}</span>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="ws-nested-card">
                  <DetailsView data={value as Record<string, unknown>} />
                </div>
              )}
            </div>
          );
        }
        return (
          <div key={key} className="ws-detail-item">
            <span className="ws-detail-label">{humanLabel(key)}</span>
            <span className="ws-detail-value">{formatCell(key, value)}</span>
          </div>
        );
      })}
    </div>
  );
}

export default function ModuleWorkspace({ moduleDef }: { moduleDef: ModuleDefinition }) {
  const [activeTab, setActiveTab] = useState<ExtraTabDef | null>(null);
  const [rows, setRows] = useState<Record<string, unknown>[]>([]);
  const [rawData, setRawData] = useState<unknown>(null);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [showCreate, setShowCreate] = useState(false);
  const [selected, setSelected] = useState<Record<string, unknown> | null>(null);
  const [formState, setFormState] = useState<Record<string, string>>({});
  const [pendingAction, setPendingAction] = useState<{ action: RowActionDef; row: Record<string, unknown> } | null>(null);
  const [actionForm, setActionForm] = useState<Record<string, string>>({});
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const effectiveEndpoint = activeTab?.endpoint ?? moduleDef.listEndpoint;
  const effectiveCreateEndpoint = activeTab?.createEndpoint ?? (activeTab ? undefined : moduleDef.createEndpoint);
  const effectiveCreateFields = activeTab?.createFields ?? (activeTab ? undefined : moduleDef.createFields);
  const effectiveIdField = activeTab?.idField ?? moduleDef.idField;
  const effectiveTitleField = activeTab?.titleField ?? moduleDef.titleField;
  const effectiveSubtitleFields = activeTab?.subtitleFields ?? moduleDef.subtitleFields ?? [];
  const effectiveStatusField = activeTab?.statusField ?? moduleDef.statusField;
  const effectiveRowActions = activeTab?.rowActions ?? (activeTab ? [] : moduleDef.rowActions ?? []);
  const effectiveUpload = activeTab?.multipartUpload ?? (!activeTab && Boolean(moduleDef.multipartUpload));

  useEffect(() => {
    setActiveTab(null);
    setShowCreate(false);
    setSelected(null);
    setPendingAction(null);
    setSearch('');
    setError('');
    setMessage('');
    setUploadFile(null);
    setFormState(defaultsFor(moduleDef.createFields));
  }, [moduleDef]);

  const loadData = useCallback(async (endpoint: string) => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get(endpoint);
      setRawData(res.data);
      setRows(Array.isArray(res.data) ? (res.data as Record<string, unknown>[]) : []);
    } catch (reason) {
      setRows([]);
      setRawData(null);
      setError(reason instanceof Error ? reason.message : 'Unable to load records');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab?.method && activeTab.method !== 'GET') return;
    void loadData(effectiveEndpoint);
  }, [activeTab, effectiveEndpoint, loadData]);

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    if (!effectiveCreateEndpoint) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      if (effectiveUpload) {
        if (!uploadFile) throw new Error('Select a PDF, JPG or PNG file first.');
        const form = new FormData();
        form.set('file', uploadFile);
        for (const f of effectiveCreateFields ?? []) {
          const val = (formState[f.key] ?? '').trim();
          if (val) form.set(f.key, val);
        }
        const res = await api.upload(effectiveCreateEndpoint, form);
        setMessage('File uploaded successfully.');
        setUploadFile(null);
        setSelected(res.data as Record<string, unknown>);
      } else {
        const { payload, error: validationErr } = buildPayload(effectiveCreateFields ?? [], formState);
        if (validationErr || !payload) {
          setError(validationErr ?? 'Please check the form fields.');
          setBusy(false);
          return;
        }
        const res = await api.post(effectiveCreateEndpoint, payload);
        setMessage('Saved successfully.');
        if (res.data && typeof res.data === 'object') {
          setSelected(res.data as Record<string, unknown>);
        }
      }
      setShowCreate(false);
      await loadData(effectiveEndpoint);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to save record');
    } finally {
      setBusy(false);
    }
  }

  async function executeRowAction(action: RowActionDef, row: Record<string, unknown>, payload?: Record<string, unknown>) {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const url = action.path(row);
      const body = payload ?? (typeof action.body === 'function' ? action.body(row) : action.body);
      const res =
        action.method === 'GET'
          ? await api.get(url)
          : action.method === 'DELETE'
            ? await api.delete(url)
            : action.method === 'PATCH'
              ? await api.patch(url, body ?? {})
              : await api.post(url, body);
      setMessage(`${action.label} completed.`);
      setPendingAction(null);
      if (res.data && typeof res.data === 'object') {
        setSelected(res.data as Record<string, unknown>);
      }
      if (action.method !== 'GET') {
        await loadData(effectiveEndpoint);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : `${action.label} could not be completed`);
    } finally {
      setBusy(false);
    }
  }

  function triggerRowAction(action: RowActionDef, row: Record<string, unknown>) {
    if (action.fields && action.fields.length > 0) {
      setPendingAction({ action, row });
      setActionForm(defaultsFor(action.fields));
      setError('');
      setMessage('');
      return;
    }
    void executeRowAction(action, row);
  }

  async function submitActionForm(event: FormEvent) {
    event.preventDefault();
    if (!pendingAction) return;
    const { payload, error: validationErr } = buildPayload(pendingAction.action.fields ?? [], actionForm);
    if (validationErr || !payload) {
      setError(validationErr ?? 'Please check the form fields.');
      return;
    }
    await executeRowAction(pendingAction.action, pendingAction.row, payload);
  }

  async function selectTab(link: ExtraTabDef | null) {
    setError('');
    setMessage('');
    setSelected(null);
    setPendingAction(null);
    setShowCreate(false);
    setSearch('');
    if (!link) {
      setActiveTab(null);
      setFormState(defaultsFor(moduleDef.createFields));
      return;
    }
    setActiveTab(link);
    setFormState(defaultsFor(link.createFields));
    if (link.method === 'POST' && !link.fields) {
      setBusy(true);
      try {
        const res = await api.post(link.endpoint, link.body ?? {});
        setRawData(res.data);
        setRows(Array.isArray(res.data) ? (res.data as Record<string, unknown>[]) : []);
        setMessage(`${link.label} completed.`);
      } catch (reason) {
        setRawData(null);
        setRows([]);
        setError(reason instanceof Error ? reason.message : 'Action could not be completed');
      } finally {
        setBusy(false);
      }
    } else if (link.method === 'POST' && link.fields) {
      setRawData(null);
      setRows([]);
      setShowCreate(true);
    }
  }

  async function submitTabPost(event: FormEvent) {
    event.preventDefault();
    if (!activeTab?.fields) return;
    const { payload, error: validationErr } = buildPayload(activeTab.fields, formState);
    if (validationErr || !payload) {
      setError(validationErr ?? 'Please check the form fields.');
      return;
    }
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = activeTab.method === 'PATCH'
        ? await api.patch(activeTab.endpoint, payload)
        : await api.post(activeTab.endpoint, payload);
      setRawData(res.data);
      setMessage(`${activeTab.label} completed.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Request could not be completed');
    } finally {
      setBusy(false);
    }
  }

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((row) => JSON.stringify(row).toLowerCase().includes(q));
  }, [rows, search]);

  return (
    <div className="ws-module">
      <div className="ws-card">
        <div className="ws-card-head">
          <div>
            <span className="ws-eyebrow">{moduleDef.phase.toUpperCase()}</span>
            <h2>{moduleDef.icon} {moduleDef.label}</h2>
            <p>{moduleDef.description}</p>
          </div>
          <div className="ws-head-actions">
            {(!activeTab?.method || activeTab.method === 'GET') && (
              <button className="company-secondary" onClick={() => void loadData(effectiveEndpoint)} disabled={loading}>↻ Refresh</button>
            )}
            {effectiveCreateEndpoint && (
              <button className="company-primary" onClick={() => { setShowCreate((v) => !v); setPendingAction(null); }}>
                {showCreate ? 'Cancel' : effectiveUpload ? '↑ Upload' : '＋ Create New'}
              </button>
            )}
          </div>
        </div>

        {moduleDef.providerRequired && (
          <div className="ws-provider-banner">
            <strong>Integration note:</strong> {moduleDef.providerNote}
          </div>
        )}

        {moduleDef.extraLinks && moduleDef.extraLinks.length > 0 && (
          <div className="ws-phase-tabs">
            <button type="button" className={!activeTab ? 'active' : ''} onClick={() => void selectTab(null)}>
              Overview
            </button>
            {moduleDef.extraLinks.map((link) => (
              <button
                key={link.label}
                type="button"
                className={activeTab?.label === link.label ? 'active' : ''}
                onClick={() => void selectTab(link)}
              >
                {link.label}
              </button>
            ))}
          </div>
        )}

        {message && <div className="company-success">{message}</div>}
        {error && <div className="company-error">{error}</div>}

        {activeTab?.fields && activeTab.method && activeTab.method !== 'GET' && (
          <form className="ws-create-form" onSubmit={(e) => void submitTabPost(e)}>
            <h3>{activeTab.label}</h3>
            <div className="ws-form-grid">
              {activeTab.fields.map((f) => renderField(f, formState, setFormState))}
            </div>
            <div className="ws-wizard-actions">
              <span className="ws-muted">All amounts are in Indian Rupees (INR).</span>
              <button className="company-primary" type="submit" disabled={busy}>{busy ? 'Submitting…' : activeTab.label}</button>
            </div>
          </form>
        )}

        {showCreate && effectiveCreateEndpoint && (effectiveCreateFields || effectiveUpload) && (
          <form className="ws-create-form" onSubmit={(e) => void handleCreate(e)}>
            <h3>{effectiveUpload ? `Upload ${activeTab?.label ?? moduleDef.label}` : `New ${activeTab?.label ?? moduleDef.label}`}</h3>
            <div className="ws-form-grid">
              {effectiveUpload && (
                <label className="wide">
                  File (PDF, JPG, PNG, max 10 MB) *
                  <input type="file" accept=".pdf,.jpg,.jpeg,.png" required onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)} />
                </label>
              )}
              {(effectiveCreateFields ?? []).map((f) => renderField(f, formState, setFormState))}
            </div>
            <div className="ws-wizard-actions">
              <span className="ws-muted">All amounts are in Indian Rupees (INR).</span>
              <button className="company-primary" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
            </div>
          </form>
        )}

        {pendingAction && (
          <form className="ws-create-form ws-action-modal" onSubmit={(e) => void submitActionForm(e)}>
            <div className="ws-card-head">
              <h3>{pendingAction.action.label}</h3>
              <button type="button" className="company-secondary" onClick={() => setPendingAction(null)}>Cancel</button>
            </div>
            <div className="ws-form-grid">
              {(pendingAction.action.fields ?? []).map((f) => renderField(f, actionForm, setActionForm))}
            </div>
            <div className="ws-wizard-actions">
              <span className="ws-muted">Please confirm the details below before submitting.</span>
              <button className="company-primary" type="submit" disabled={busy}>{busy ? 'Submitting…' : pendingAction.action.label}</button>
            </div>
          </form>
        )}

        {rows.length > 0 && (
          <div className="ws-toolbar">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={`Search ${rows.length} item(s)…`}
            />
            <span className="ws-muted">{filteredRows.length} shown</span>
          </div>
        )}

        {loading ? (
          <p className="workspace-empty">Loading records…</p>
        ) : filteredRows.length > 0 ? (
          <div className="ws-record-list">
            {filteredRows.map((row, idx) => {
              const canonicalId = row[effectiveIdField];
              const id = String(canonicalId ?? row.record_id ?? row.id ?? idx);
              const title = String(row[effectiveTitleField] ?? row.name ?? row.title ?? id);
              const statusVal = effectiveStatusField ? row[effectiveStatusField] : undefined;
              const subs = effectiveSubtitleFields
                .map((k) => {
                  const v = formatCell(k, row[k]);
                  return v && v !== '—' ? `${humanLabel(k)}: ${v}` : '';
                })
                .filter(Boolean);
              const hasCanonicalId = canonicalId !== undefined && canonicalId !== null && String(canonicalId).trim() !== '';
              return (
                <article key={`${id}-${idx}`} className="ws-record-row">
                  <div className="ws-record-main" onClick={() => setSelected(row)}>
                    <div className="ws-record-title">
                      <strong>{title}</strong>
                      {statusVal !== undefined && statusVal !== '' && (
                        <span className={`ws-badge ${String(statusVal).toLowerCase()}`}>{String(statusVal).replaceAll('_', ' ')}</span>
                      )}
                    </div>
                    {subs.length > 0 && <small>{subs.join(' · ')}</small>}
                  </div>
                  <div className="ws-record-actions">
                    {effectiveRowActions.map((action) => {
                      const disabled = busy || (!hasCanonicalId && effectiveIdField !== 'id' && !row.requirement_id);
                      return (
                        <button
                          key={action.label}
                          type="button"
                          disabled={disabled}
                          className={`ws-action-btn ${action.tone ?? 'neutral'}`}
                          onClick={() => triggerRowAction(action, row)}
                        >
                          {action.label}
                        </button>
                      );
                    })}
                    <button type="button" className="ws-action-btn neutral" onClick={() => setSelected(row)}>View details</button>
                  </div>
                </article>
              );
            })}
          </div>
        ) : rawData && typeof rawData === 'object' && !Array.isArray(rawData) ? (
          <div className="ws-summary-panel">
            <DetailsView data={rawData as Record<string, unknown>} />
          </div>
        ) : !activeTab?.fields ? (
          <p className="workspace-empty">
            No items yet. {effectiveCreateEndpoint ? 'Click "+ Create New" to get started.' : ''}
          </p>
        ) : null}

        {selected && (
          <div className="ws-detail-drawer">
            <div className="ws-card-head">
              <h3>Details</h3>
              <button type="button" className="company-secondary" onClick={() => setSelected(null)}>Close ×</button>
            </div>
            <DetailsView data={selected} />
          </div>
        )}
      </div>
    </div>
  );
}

function renderField(
  f: FormFieldDef,
  state: Record<string, string>,
  setState: (next: Record<string, string>) => void,
) {
  return (
    <label key={f.key} className={f.type === 'textarea' ? 'wide' : ''}>
      {f.label}{f.required ? ' *' : ''}
      {f.type === 'textarea' ? (
        <textarea
          required={f.required}
          placeholder={f.placeholder}
          value={state[f.key] ?? ''}
          onChange={(e) => setState({ ...state, [f.key]: e.target.value })}
        />
      ) : f.type === 'select' || f.type === 'boolean' ? (
        <select
          required={f.required}
          value={state[f.key] ?? ''}
          onChange={(e) => setState({ ...state, [f.key]: e.target.value })}
        >
          <option value="">Select…</option>
          {f.type === 'boolean' ? (
            <>
              <option value="true">Yes</option>
              <option value="false">No</option>
            </>
          ) : (
            f.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)
          )}
        </select>
      ) : (
        <input
          type={f.type === 'number' || f.type === 'paise' ? 'number' : f.type === 'datetime' ? 'datetime-local' : 'text'}
          step={f.type === 'paise' ? '0.01' : undefined}
          required={f.required}
          placeholder={f.placeholder}
          value={state[f.key] ?? ''}
          onChange={(e) => setState({ ...state, [f.key]: e.target.value })}
        />
      )}
    </label>
  );
}
