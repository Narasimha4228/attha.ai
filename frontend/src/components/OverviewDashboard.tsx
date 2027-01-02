import { useEffect, useState } from 'react';
import { api } from '../api';
import type { AuthUser, PlatformDomain } from '../types';

type Summary = Record<string, number>;

const DOMAIN_ROUTES: Record<string, string> = {
  identity: 'sessions',
  users: 'users',
  registry: 'vendors',
  classification: 'classifications',
  indents: 'indents-dashboard',
  requirements: 'requirements',
  matchmaking: 'matching',
  rfq: 'rfqs',
  auction: 'auctions',
  selection: 'evaluations',
  contracts: 'contracts',
  projects: 'projects',
  milestones: 'milestones',
  approvals: 'milestone-approvals',
  quality: 'quality',
  consultants: 'consultants',
  vault: 'vaults',
  payments: 'payments',
  commission: 'commissions',
  settlement: 'ledger',
  disputes: 'disputes',
  signatures: 'digital-identity',
  notifications: 'notifications',
  analytics: 'analytics',
  audit: 'security',
  admin: 'admin',
  facilitation: 'facilitation-centres',
  integrations: 'admin',
  ai: 'ai',
  blockchain: 'blockchain',
};

export default function OverviewDashboard({
  user,
  onNavigate,
}: {
  user: AuthUser;
  onNavigate: (viewId: string) => void;
}) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [domains, setDomains] = useState<PlatformDomain[]>([]);
  const [online, setOnline] = useState<boolean | null>(null);
  const [error, setError] = useState('');
  const [phaseFilter, setPhaseFilter] = useState('All');

  useEffect(() => {
    void Promise.all([
      api.get<Summary>('/api/v1/analytics/dashboard/summary'),
      api.get<PlatformDomain[]>('/api/v1/platform/domains'),
      api.get<{ status?: string; database?: string }>('/api/v1/health'),
    ])
      .then(([sumRes, domRes, healthRes]) => {
        setSummary(sumRes.data ?? {});
        setDomains(Array.isArray(domRes.data) ? domRes.data : []);
        setOnline(healthRes.data?.database === 'connected');
      })
      .catch((reason) => setError(reason instanceof Error ? reason.message : 'Unable to load dashboard overview'));
  }, []);

  const kpis = [
    { label: 'Requirements', value: summary?.requirements_count ?? 0, target: 'requirements', accent: 'blue' },
    { label: 'Verified Vendors', value: (summary?.verified_vendors_count ?? 0) + (summary?.verified_companies_count ?? 0), target: 'vendors', accent: 'teal' },
    { label: 'Open Auctions', value: summary?.auctions_open_count ?? 0, target: 'auctions', accent: 'orange' },
    { label: 'Active Projects', value: summary?.projects_count ?? 0, target: 'projects', accent: 'purple' },
    { label: 'Pending Approvals', value: summary?.pending_approvals_count ?? 0, target: 'milestone-approvals', accent: 'gold' },
    { label: 'Payment Orders', value: summary?.payment_orders_count ?? 0, target: 'payments', accent: 'green' },
    { label: 'Open Disputes', value: summary?.disputes_open_count ?? 0, target: 'disputes', accent: 'rose' },
    { label: 'Unread Alerts', value: summary?.unread_notifications_count ?? 0, target: 'notifications', accent: 'blue' },
  ];

  const phases = ['All', 'Foundation', 'Marketplace', 'Procurement', 'Execution', 'Finance', 'Enterprise'];
  const visibleDomains = phaseFilter === 'All' ? domains : domains.filter((d) => d.phase === phaseFilter);

  return (
    <div className="ws-overview">
      <div className="ws-welcome">
        <div>
          <span className="ws-eyebrow">WORKSPACE OVERVIEW · {user.account_type.replaceAll('_', ' ').toUpperCase()}</span>
          <h1>Welcome back, {user.full_name}</h1>
          <p>Manage sourcing requirements, verified manufacturing partners, projects, approvals and payments in one place.</p>
        </div>
        <div className="ws-welcome-actions">
          {online !== null && (
            <span className={`ws-health-pill ${online ? 'ok' : 'warn'}`}>
              ● {online ? 'All systems online' : 'Service degraded'}
            </span>
          )}
          {['buyer', 'facilitation_centre', 'administrator'].includes(user.account_type) && (
            <button className="company-primary" onClick={() => onNavigate('indents-new')}>＋ Raise Indent</button>
          )}
          <button className="company-secondary" onClick={() => onNavigate('indents-role-dash')}>My Role Dashboard</button>
          <button className="company-secondary" onClick={() => onNavigate('matching')}>Find Manufacturers</button>
        </div>
      </div>

      {error && <div className="company-error">{error}</div>}

      <section className="ws-kpi-grid">
        {kpis.map((item) => (
          <button key={item.label} type="button" className="ws-kpi-card" onClick={() => onNavigate(item.target)}>
            <span>{item.label}</span>
            <strong className={`ws-accent-${item.accent}`}>{summary ? item.value.toLocaleString('en-IN') : '…'}</strong>
            <small>View details →</small>
          </button>
        ))}
      </section>

      <section className="ws-card">
        <div className="ws-card-head">
          <div>
            <span className="ws-eyebrow">SOURCING WORKFLOW</span>
            <h2>Manufacturing Outsourcing Lifecycle</h2>
          </div>
        </div>
        <div className="ws-lifecycle-strip">
          {[
            ['Registration', 'wizard'],
            ['Requirements', 'requirements'],
            ['AI Matching', 'matching'],
            ['RFQs', 'rfqs'],
            ['Reverse Auction', 'auctions'],
            ['Evaluation', 'evaluations'],
            ['Contracts & POs', 'contracts'],
            ['Projects', 'projects'],
            ['Milestones', 'milestones'],
            ['Approvals', 'milestone-approvals'],
            ['Quality', 'quality'],
            ['Payments', 'payments'],
            ['Settlement & Ledger', 'ledger'],
          ].map(([label, target]) => (
            <button key={label} type="button" onClick={() => onNavigate(target)} className="ws-flow-pill">
              {label}
            </button>
          ))}
        </div>
      </section>

      <section className="ws-card">
        <div className="ws-card-head">
          <div>
            <span className="ws-eyebrow">WORKSPACE</span>
            <h2>Platform Areas</h2>
            <p>Jump directly to any sourcing, execution, finance or administration area.</p>
          </div>
        </div>
        <div className="ws-phase-tabs">
          {phases.map((p) => (
            <button key={p} type="button" className={phaseFilter === p ? 'active' : ''} onClick={() => setPhaseFilter(p)}>
              {p}
            </button>
          ))}
        </div>
        <div className="ws-domain-grid">
          {visibleDomains.map((d) => (
            <button
              key={d.id}
              type="button"
              className="ws-domain-card"
              onClick={() => onNavigate(DOMAIN_ROUTES[d.id] ?? 'overview')}
            >
              <div className="ws-domain-top">
                <span className="ws-muted">{d.phase}</span>
                <span className={`ws-status-dot ${d.state === 'provider-required' ? 'warn' : 'ok'}`}>
                  {d.state === 'provider-required' ? 'Setup needed' : 'Ready'}
                </span>
              </div>
              <strong>{d.name}</strong>
              <small className="ws-domain-open">Open →</small>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
