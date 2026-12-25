import { useEffect, useState } from 'react';
import { api } from '../api';

type RequirementRow = { requirement_id?: string; id: string; title: string; process: string; industry: string; quantity: number };
type MatchItem = {
  vendor_id: string;
  company_name: string;
  state?: string;
  verification_status: string;
  score: number;
  factors: Record<string, number>;
  explanation: string;
};
type MatchResult = { result_id: string; requirement_id: string; matches: MatchItem[]; shortlisted_vendor_ids?: string[] };

const DEFAULT_WEIGHTS: Record<string, number> = {
  technical_capability: 25,
  machinery_infrastructure: 20,
  quality_certification: 15,
  previous_experience: 15,
  financial_capability: 10,
  location_logistics: 10,
  available_capacity: 5,
};

export default function MatchmakingPanel() {
  const [requirements, setRequirements] = useState<RequirementRow[]>([]);
  const [selectedReq, setSelectedReq] = useState('');
  const [weights, setWeights] = useState<Record<string, number>>(DEFAULT_WEIGHTS);
  const [result, setResult] = useState<MatchResult | null>(null);
  const [shortlist, setShortlist] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    void api
      .get<RequirementRow[]>('/api/v1/requirements')
      .then((res) => {
        const list = Array.isArray(res.data) ? res.data : [];
        setRequirements(list);
        if (list.length > 0) setSelectedReq(list[0].requirement_id ?? list[0].id);
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Unable to load requirements'));
  }, []);

  async function runMatch() {
    if (!selectedReq) {
      setError('Create or select a buyer requirement first.');
      return;
    }
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await api.post<{ result: MatchResult }>(`/api/v1/matching/requirements/${selectedReq}/match`, {
        weights,
        limit: 10,
      });
      setResult(res.data.result);
      setShortlist(res.data.result.shortlisted_vendor_ids ?? []);
      setMessage(`Ranked ${res.data.result.matches.length} verified manufacturer(s). Advisory only — buyer selection required.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Matchmaking failed');
    } finally {
      setBusy(false);
    }
  }

  async function saveShortlist() {
    if (!selectedReq || shortlist.length === 0) return;
    setBusy(true);
    setError('');
    try {
      await api.post(`/api/v1/matching/requirements/${selectedReq}/shortlist`, { vendor_ids: shortlist });
      setMessage(`Shortlisted ${shortlist.length} vendor(s) for ${selectedReq}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Shortlist save failed');
    } finally {
      setBusy(false);
    }
  }

  async function sendFeedback(useful: boolean) {
    if (!result) return;
    try {
      await api.post(`/api/v1/matching/results/${result.result_id}/feedback`, {
        useful,
        comments: useful ? 'Helpful ranking' : 'Needs weight adjustment',
      });
      setMessage('Feedback recorded.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Feedback failed');
    }
  }

  function toggleShortlist(vid: string) {
    setShortlist((cur) => (cur.includes(vid) ? cur.filter((id) => id !== vid) : [...cur, vid]));
  }

  const totalWeight = Object.values(weights).reduce((a, b) => a + b, 0);

  return (
    <div className="ws-module">
      <div className="ws-card">
        <div className="ws-card-head">
          <div>
            <span className="ws-eyebrow">MARKETPLACE</span>
            <h2>🎯 AI Matchmaking</h2>
            <p>Explainable multi-factor ranking across verified manufacturers. Final supplier selection always stays with the buyer.</p>
          </div>
          <button className="company-primary" disabled={busy || !selectedReq} onClick={() => void runMatch()}>
            {busy ? 'Scoring…' : '⚡ Run Matchmaking'}
          </button>
        </div>

        {message && <div className="company-success">{message}</div>}
        {error && <div className="company-error">{error}</div>}

        <div className="ws-form-grid">
          <label className="wide">
            Select Buyer Requirement
            <select value={selectedReq} onChange={(e) => setSelectedReq(e.target.value)}>
              {requirements.length === 0 && <option value="">No requirements found — create one in Module 05 first</option>}
              {requirements.map((r) => {
                const rid = r.requirement_id ?? r.id;
                return (
                  <option key={rid} value={rid}>
                    {r.title} ({r.process} · Qty {r.quantity}) — {rid}
                  </option>
                );
              })}
            </select>
          </label>
        </div>

        <div className="ws-weights-box">
          <div className="ws-card-head">
            <h3>Evaluation Factor Weights</h3>
            <span className="ws-badge approved">Total: {totalWeight}%</span>
          </div>
          <div className="ws-form-grid">
            {Object.entries(weights).map(([key, val]) => (
              <label key={key}>
                {key.replaceAll('_', ' ')} ({val}%)
                <input
                  type="range"
                  min={0}
                  max={50}
                  value={val}
                  onChange={(e) => setWeights({ ...weights, [key]: Number(e.target.value) })}
                />
              </label>
            ))}
          </div>
        </div>

        {result && (
          <div className="ws-record-list">
            <div className="ws-card-head">
              <h3>Ranked Matches ({result.matches.length})</h3>
              <div className="ws-head-actions">
                <button className="ws-action-btn success" disabled={shortlist.length === 0 || busy} onClick={() => void saveShortlist()}>
                  Save Shortlist ({shortlist.length})
                </button>
                <button className="ws-action-btn primary" onClick={() => void sendFeedback(true)}>👍 Useful</button>
                <button className="ws-action-btn neutral" onClick={() => void sendFeedback(false)}>👎 Adjust</button>
              </div>
            </div>
            {result.matches.length === 0 ? (
              <p className="workspace-empty">No verified vendors or companies matched yet. Verify a vendor in Module 03 or Admin first.</p>
            ) : (
              result.matches.map((m) => (
                <article key={m.vendor_id} className="ws-record-row">
                  <div className="ws-record-main">
                    <div className="ws-record-title">
                      <strong>{m.company_name}</strong>
                      <code>{m.vendor_id}</code>
                      <span className="ws-badge verified">{m.score} / 100</span>
                    </div>
                    <small>{m.explanation}</small>
                    <div className="ws-factor-bars">
                      {Object.entries(m.factors).map(([fk, fv]) => (
                        <div key={fk} className="ws-factor-chip">
                          <span>{fk.replaceAll('_', ' ')}</span>
                          <div className="ws-bar"><i style={{ width: `${Math.min(100, fv)}%` }} /></div>
                          <b>{fv}</b>
                        </div>
                      ))}
                    </div>
                  </div>
                  <div className="ws-record-actions">
                    <button
                      type="button"
                      className={`ws-action-btn ${shortlist.includes(m.vendor_id) ? 'success' : 'primary'}`}
                      onClick={() => toggleShortlist(m.vendor_id)}
                    >
                      {shortlist.includes(m.vendor_id) ? '✓ Shortlisted' : '＋ Shortlist'}
                    </button>
                  </div>
                </article>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
