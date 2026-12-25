import { useEffect, useMemo, useState } from 'react';
import { api, ApiError } from './api';
import LedgerPanel from './components/LedgerPanel';
import MatchmakingPanel from './components/MatchmakingPanel';
import ModuleWorkspace from './components/ModuleWorkspace';
import OverviewDashboard from './components/OverviewDashboard';
import RegistrationWizard from './components/RegistrationWizard';
import { MODULES } from './modulesConfig';
import type { AuthUser, Company } from './types';

type NavItem = { id: string; label: string; icon: string; phase: string };

const PHASES = ['Foundation', 'Marketplace', 'Procurement', 'Execution', 'Finance', 'Enterprise'] as const;

const SPECIAL_ITEMS: NavItem[] = [
  { id: 'matching', label: 'AI Matchmaking', icon: '🎯', phase: 'Marketplace' },
  { id: 'ledger', label: 'Settlement & Ledger', icon: '📒', phase: 'Finance' },
];

export default function ManufacturerWorkspace({
  user,
  onSignOut,
}: {
  user: AuthUser;
  onSignOut: () => void;
}) {
  const isVendor = user.account_type === 'vendor' || user.account_type === 'manufacturer';
  const isConsultant = user.account_type.includes('consultant') || user.account_type === 'quality_inspector';
  const [activeView, setActiveView] = useState('overview');
  const [navSearch, setNavSearch] = useState('');
  const [company, setCompany] = useState<Company | null>(null);
  const [profile, setProfile] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    void (async () => {
      try {
        if (isVendor) {
          const res = await api.get<{ company: Company }>('/api/v1/companies/my-company');
          setCompany(res.data.company);
          setProfile(res.data.company.registration_profile ?? {});
        } else if (isConsultant) {
          const res = await api.get<{ registration_profile: Record<string, string> }>('/api/v1/users/me/registration-profile');
          setProfile(res.data.registration_profile ?? {});
        }
      } catch (reason) {
        if (!(reason instanceof ApiError && reason.status === 404)) {
          // Non-fatal
        }
      } finally {
        setLoading(false);
      }
    })();
  }, [isConsultant, isVendor]);

  const allNavItems = useMemo<NavItem[]>(() => {
    const base: NavItem[] = MODULES.map((m) => ({
      id: m.id,
      label: m.label,
      icon: m.icon,
      phase: m.phase,
    }));
    const merged = [...base, ...SPECIAL_ITEMS];
    const q = navSearch.trim().toLowerCase();
    if (!q) return merged;
    return merged.filter((m) => m.label.toLowerCase().includes(q) || m.phase.toLowerCase().includes(q));
  }, [navSearch]);

  const activeModule = useMemo(() => MODULES.find((m) => m.id === activeView), [activeView]);

  if (loading) return <main className="company-loading">Loading your Attha.ai workspace…</main>;

  return (
    <div className="company-shell">
      <header className="company-topbar">
        <button type="button" className="company-brand ws-brand-btn" onClick={() => setActiveView('overview')}>
          Attha<span>.ai</span>
        </button>
        <label className="company-global-search">
          <span>⌕</span>
          <input
            value={navSearch}
            onChange={(e) => setNavSearch(e.target.value)}
            placeholder="Search workspace modules…"
          />
        </label>
        <button className="topbar-icon" aria-label="Notifications" onClick={() => setActiveView('notifications')}>
          ♢
        </button>
        <button className="company-profile" onClick={onSignOut} title="Sign out">
          <span>{user.full_name.slice(0, 2).toUpperCase()}</span>
          <span>
            <b>{company?.company_name ?? user.full_name}</b>
            <small>{user.account_type.replaceAll('_', ' ')} · Sign out</small>
          </span>
        </button>
      </header>

      <aside className="company-sidebar ws-sidebar">
        <div className="company-side-hero">
          <span>▦</span>
          <strong>{company?.company_name ?? user.full_name}</strong>
          <small>{user.account_type.replaceAll('_', ' ')}</small>
        </div>

        <button className={activeView === 'overview' ? 'company-nav active' : 'company-nav'} onClick={() => setActiveView('overview')}>
          <span>⌂</span>Overview
        </button>
        {(isVendor || isConsultant) && (
          <button className={activeView === 'wizard' ? 'company-nav active' : 'company-nav'} onClick={() => setActiveView('wizard')}>
            <span>▧</span>{isVendor ? 'Company Registration' : 'Consultant Profile'}
          </button>
        )}

        {PHASES.map((phase) => {
          const items = allNavItems.filter((m) => m.phase === phase);
          if (items.length === 0) return null;
          return (
            <div key={phase} className="ws-nav-group">
              <div className="ws-nav-label">{phase}</div>
              {items.map((item) => (
                <button
                  key={item.id}
                  className={activeView === item.id ? 'company-nav active' : 'company-nav'}
                  onClick={() => setActiveView(item.id)}
                >
                  <span>{item.icon}</span>
                  <em>{item.label}</em>
                </button>
              ))}
            </div>
          );
        })}

        <div className="company-support">
          <b>Need help?</b>
          <a href="mailto:support@attha.ai">Workspace support →</a>
        </div>
      </aside>

      <main className="company-main">
        {activeView === 'overview' ? (
          <OverviewDashboard user={user} onNavigate={setActiveView} />
        ) : activeView === 'wizard' ? (
          <RegistrationWizard
            user={user}
            company={company}
            profile={profile}
            onCompanyChange={setCompany}
            onProfileChange={setProfile}
          />
        ) : activeView === 'matching' ? (
          <MatchmakingPanel />
        ) : activeView === 'ledger' ? (
          <LedgerPanel />
        ) : activeModule ? (
          <ModuleWorkspace moduleDef={activeModule} />
        ) : (
          <OverviewDashboard user={user} onNavigate={setActiveView} />
        )}

        <footer className="company-footer">
          ATTHA.AI · MANUFACTURING, CONNECTED <span>Your data is visible only to authorized workspace members.</span>
        </footer>
      </main>
    </div>
  );
}
