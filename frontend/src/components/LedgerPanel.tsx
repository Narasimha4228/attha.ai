import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { api, formatPaise } from '../api';

type Account = { account_code: string; name: string; account_type: string };
type TrialBalance = { accounts: { account_code: string; debit_paise: number; credit_paise: number; net_paise: number }[]; total_debit_paise: number; total_credit_paise: number; balanced: boolean };
type Settlement = { settlement_id: string; payment_order_id: string; beneficiary_id: string; gross_amount_paise: number; commission_paise: number; net_amount_paise: number; status: string; reconciled: boolean };

export default function LedgerPanel() {
  const [tab, setTab] = useState<'journal' | 'trial' | 'accounts' | 'settlements'>('trial');
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [trial, setTrial] = useState<TrialBalance | null>(null);
  const [settlements, setSettlements] = useState<Settlement[]>([]);
  const [journals, setJournals] = useState<Record<string, unknown>[]>([]);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  const [desc, setDesc] = useState('');
  const [debitCode, setDebitCode] = useState('1000');
  const [creditCode, setCreditCode] = useState('4000');
  const [amountInr, setAmountInr] = useState('');

  const [settlePayId, setSettlePayId] = useState('');
  const [settleBenId, setSettleBenId] = useState('');
  const [settleGross, setSettleGross] = useState('');
  const [settleComm, setSettleComm] = useState('0');

  const refreshAll = useCallback(async () => {
    setError('');
    try {
      const [acctRes, tbRes, jrnRes, stlRes] = await Promise.all([
        api.get<Account[]>('/api/v1/ledger/accounts'),
        api.get<TrialBalance>('/api/v1/ledger/trial-balance'),
        api.get<Record<string, unknown>[]>('/api/v1/ledger/journals'),
        api.get<Settlement[]>('/api/v1/settlements'),
      ]);
      setAccounts(acctRes.data ?? []);
      setTrial(tbRes.data ?? null);
      setJournals(Array.isArray(jrnRes.data) ? jrnRes.data : []);
      setSettlements(Array.isArray(stlRes.data) ? stlRes.data : []);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Ledger requires finance_officer, finance_partner, auditor or administrator role.');
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  async function postJournal(event: FormEvent) {
    event.preventDefault();
    const paise = Math.round(Number(amountInr) * 100);
    if (!Number.isFinite(paise) || paise <= 0) {
      setError('Enter a valid positive INR amount.');
      return;
    }
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await api.post('/api/v1/ledger/journals', {
        description: desc.trim(),
        reference_type: 'manual',
        lines: [
          { account_code: debitCode, debit_paise: paise, credit_paise: 0, memo: desc.trim() },
          { account_code: creditCode, debit_paise: 0, credit_paise: paise, memo: desc.trim() },
        ],
      });
      setMessage(`Balanced immutable journal posted for ${formatPaise(paise)}.`);
      setDesc('');
      setAmountInr('');
      await refreshAll();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Journal post failed');
    } finally {
      setBusy(false);
    }
  }

  async function createSettlement(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await api.post('/api/v1/settlements', {
        payment_order_id: settlePayId.trim(),
        beneficiary_id: settleBenId.trim(),
        gross_amount_paise: Math.round(Number(settleGross) * 100),
        commission_paise: Math.round(Number(settleComm || '0') * 100),
      });
      setMessage('Settlement instruction created.');
      setSettlePayId('');
      setSettleBenId('');
      setSettleGross('');
      await refreshAll();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Settlement creation failed');
    } finally {
      setBusy(false);
    }
  }

  async function settlementAction(id: string, kind: 'approve' | 'reconcile') {
    setBusy(true);
    setError('');
    try {
      await api.post(`/api/v1/settlements/${id}/${kind}`);
      setMessage(`Settlement ${kind}d.`);
      await refreshAll();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Settlement update failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ws-module">
      <div className="ws-card">
        <div className="ws-card-head">
          <div>
            <span className="ws-eyebrow">FINANCE</span>
            <h2>📒 Double-Entry Ledger &amp; Settlements</h2>
            <p>Append-only balanced journals and vendor settlement records in INR.</p>
          </div>
          <button className="company-secondary" onClick={() => void refreshAll()}>↻ Refresh</button>
        </div>

        <div className="ws-phase-tabs">
          <button type="button" className={tab === 'trial' ? 'active' : ''} onClick={() => setTab('trial')}>Trial Balance</button>
          <button type="button" className={tab === 'journal' ? 'active' : ''} onClick={() => setTab('journal')}>Post Journal ({journals.length})</button>
          <button type="button" className={tab === 'accounts' ? 'active' : ''} onClick={() => setTab('accounts')}>Chart of Accounts ({accounts.length})</button>
          <button type="button" className={tab === 'settlements' ? 'active' : ''} onClick={() => setTab('settlements')}>Settlements ({settlements.length})</button>
        </div>

        {message && <div className="company-success">{message}</div>}
        {error && <div className="company-error">{error}</div>}

        {tab === 'trial' && trial && (
          <div>
            <div className="ws-kpi-grid">
              <div className="ws-kpi-card"><span>Total Debits</span><strong className="ws-accent-blue">{formatPaise(trial.total_debit_paise)}</strong></div>
              <div className="ws-kpi-card"><span>Total Credits</span><strong className="ws-accent-teal">{formatPaise(trial.total_credit_paise)}</strong></div>
              <div className="ws-kpi-card"><span>Balanced</span><strong className={trial.balanced ? 'ws-accent-green' : 'ws-accent-rose'}>{trial.balanced ? 'YES' : 'NO'}</strong></div>
            </div>
            <div className="ws-record-list" style={{ marginTop: 14 }}>
              {trial.accounts.length === 0 ? (
                <p className="workspace-empty">No journal postings yet. Use the "Post Journal" tab to record balanced entries.</p>
              ) : (
                trial.accounts.map((a) => (
                  <div key={a.account_code} className="ws-record-row">
                    <div className="ws-record-main">
                      <strong>Account {a.account_code}</strong>
                      <small>Debit: {formatPaise(a.debit_paise)} · Credit: {formatPaise(a.credit_paise)}</small>
                    </div>
                    <span className="ws-badge approved">Net: {formatPaise(a.net_paise)}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {tab === 'journal' && (
          <>
            <form className="ws-create-form" onSubmit={(e) => void postJournal(e)}>
              <h3>Post Balanced Double-Entry Journal</h3>
              <div className="ws-form-grid">
                <label className="wide">Description *<input required value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="Milestone settlement entry" /></label>
                <label>Debit Account *
                  <select value={debitCode} onChange={(e) => setDebitCode(e.target.value)}>
                    {accounts.map((a) => <option key={a.account_code} value={a.account_code}>{a.account_code} — {a.name}</option>)}
                  </select>
                </label>
                <label>Credit Account *
                  <select value={creditCode} onChange={(e) => setCreditCode(e.target.value)}>
                    {accounts.map((a) => <option key={a.account_code} value={a.account_code}>{a.account_code} — {a.name}</option>)}
                  </select>
                </label>
                <label>Amount (INR) *<input type="number" step="0.01" min="0.01" required value={amountInr} onChange={(e) => setAmountInr(e.target.value)} /></label>
              </div>
              <div className="ws-wizard-actions">
                <span className="ws-muted">Debits and credits are balanced automatically. Posted entries cannot be edited.</span>
                <button className="company-primary" type="submit" disabled={busy}>{busy ? 'Posting…' : 'Post Journal'}</button>
              </div>
            </form>
            <div className="ws-record-list">
              {journals.map((j) => (
                <div key={String(j.journal_id)} className="ws-record-row">
                  <div className="ws-record-main">
                    <div className="ws-record-title"><strong>{String(j.description)}</strong><code>{String(j.journal_id)}</code></div>
                    <small>Debit/Credit: {formatPaise(j.total_debit_paise)} · Immutable</small>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        {tab === 'accounts' && (
          <div className="ws-record-list">
            {accounts.map((a) => (
              <div key={a.account_code} className="ws-record-row">
                <div className="ws-record-main">
                  <div className="ws-record-title"><strong>{a.name}</strong><code>{a.account_code}</code></div>
                </div>
                <span className="ws-badge">{a.account_type}</span>
              </div>
            ))}
          </div>
        )}

        {tab === 'settlements' && (
          <>
            <form className="ws-create-form" onSubmit={(e) => void createSettlement(e)}>
              <h3>Create Settlement Instruction</h3>
              <div className="ws-form-grid">
                <label>Payment Order ID *<input required value={settlePayId} onChange={(e) => setSettlePayId(e.target.value)} /></label>
                <label>Beneficiary ID *<input required value={settleBenId} onChange={(e) => setSettleBenId(e.target.value)} /></label>
                <label>Gross Amount (INR) *<input type="number" step="0.01" required value={settleGross} onChange={(e) => setSettleGross(e.target.value)} /></label>
                <label>Commission (INR)<input type="number" step="0.01" value={settleComm} onChange={(e) => setSettleComm(e.target.value)} /></label>
              </div>
              <div className="ws-wizard-actions">
                <span className="ws-muted">Net vendor payout is calculated automatically after commission.</span>
                <button className="company-primary" type="submit" disabled={busy}>Create Settlement</button>
              </div>
            </form>
            <div className="ws-record-list">
              {settlements.map((s) => (
                <div key={s.settlement_id} className="ws-record-row">
                  <div className="ws-record-main">
                    <div className="ws-record-title"><strong>{s.settlement_id}</strong><span className="ws-badge approved">{s.status}</span></div>
                    <small>Order: {s.payment_order_id} · Gross: {formatPaise(s.gross_amount_paise)} · Net: {formatPaise(s.net_amount_paise)}</small>
                  </div>
                  <div className="ws-record-actions">
                    <button className="ws-action-btn primary" disabled={busy} onClick={() => void settlementAction(s.settlement_id, 'approve')}>Approve</button>
                    <button className="ws-action-btn success" disabled={busy} onClick={() => void settlementAction(s.settlement_id, 'reconcile')}>Reconcile</button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
