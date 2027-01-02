import { useEffect, useMemo, useState } from 'react';
import { api, ApiError } from './api';
import IndentManagement from './components/indents/IndentManagement';
import type { IndentViewId } from './components/indents/types';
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

const INDENT_MENU_ITEMS: { id: IndentViewId; label: string; icon: string; creatorOnly?: boolean; hideForManufacturer?: boolean }[] = [
  { id: 'indents-role-dash', label: 'My Role Dashboard', icon: '⚡' },
  { id: 'indents-dashboard', label: 'Indent Dashboard', icon: '📊', hideForManufacturer: true },
  { id: 'indents-new', label: 'Raise New Indent', icon: '＋', creatorOnly: true },
  { id: 'indents-all', label: 'All Indents', icon: '📋' },
  { id: 'indents-drafts', label: 'Draft Indents', icon: '📝', creatorOnly: true },
  { id: 'indents-pending', label: 'Pending Approvals', icon: '⏳', hideForManufacturer: true },
  { id: 'indents-approved', label: 'Approved Indents', icon: '✅', hideForManufacturer: true },
  { id: 'indents-rejected', label: 'Rejected / Returned Indents', icon: '↩', hideForManufacturer: true },
  { id: 'indents-tracking', label: 'Indent Tracking', icon: '🚚' },
];

export default function ManufacturerWorkspace({
  user,
  onSignOut,
  onNotify,
}: {
  user: AuthUser;
  onSignOut: () => void;
  onNotify: (message: string, type: 'success' | 'error' | 'info') => void;
}) {
  const isVendor = user.account_type === 'vendor' || user.account_type === 'manufacturer';
  const isConsultant = user.account_type.includes('consultant') || user.account_type === 'quality_inspector';
  const [activeView, setActiveView] = useState('overview');
  const [indentMenuOpen, setIndentMenuOpen] = useState(true);
  const [navSearch, setNavSearch] = useState('');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [company, setCompany] = useState<Company | null>(null);
  const [profile, setProfile] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);

  function navigate(viewId: string) {
    setActiveView(viewId);
    setMobileMenuOpen(false);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileMenuOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    document.body.style.overflow = mobileMenuOpen ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [mobileMenuOpen]);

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
        <button
          type="button"
          className="ws-mobile-menu-btn"
          aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
          aria-expanded={mobileMenuOpen}
          onClick={() => setMobileMenuOpen((open) => !open)}
        >
          {mobileMenuOpen ? '✕' : '☰'}
        </button>
        <button type="button" className="company-brand ws-brand-btn" onClick={() => navigate('overview')}>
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
        <button className="topbar-icon" aria-label="Notifications" onClick={() => navigate('notifications')}>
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

      {mobileMenuOpen && (
        <div
          className="ws-drawer-backdrop"
          aria-hidden="true"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      <aside className={`company-sidebar ws-sidebar${mobileMenuOpen ? ' mobile-open' : ''}`}>
        <div className="ws-drawer-mobile-head">
          <strong>Navigation</strong>
          <button type="button" aria-label="Close menu" onClick={() => setMobileMenuOpen(false)}>✕</button>
        </div>

        <label className="ws-drawer-search">
          <span>⌕</span>
          <input
            value={navSearch}
            onChange={(e) => setNavSearch(e.target.value)}
            placeholder="Filter modules…"
          />
        </label>

        <div className="company-side-hero">
          <span>▦</span>
          <strong>{company?.company_name ?? user.full_name}</strong>
          <small>{user.account_type.replaceAll('_', ' ')}</small>
        </div>

        <button className={activeView === 'overview' ? 'company-nav active' : 'company-nav'} onClick={() => navigate('overview')}>
          <span>⌂</span>Overview
        </button>
        <div className="ind-menu-group">
          <button
            type="button"
            className="ind-menu-toggle"
            aria-expanded={indentMenuOpen}
            onClick={() => setIndentMenuOpen((open) => !open)}
          >
            <span>📑</span>
            <em>Indent Management</em>
            <span>{indentMenuOpen ? '▾' : '▸'}</span>
          </button>
          {indentMenuOpen && (
            <div className="ind-submenu">
              {INDENT_MENU_ITEMS.filter((item) => {
                const canCreate = ['buyer', 'facilitation_centre', 'administrator'].includes(user.account_type);
                const mfgOnly = isVendor && user.account_type !== 'administrator';
                if (item.creatorOnly && !canCreate) return false;
                if (item.hideForManufacturer && mfgOnly) return false;
                return true;
              }).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={activeView === item.id ? 'active' : ''}
                  onClick={() => navigate(item.id)}
                >
                  <span>{item.icon}</span>
                  <span>{item.label}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        {(isVendor || isConsultant) && (
          <button className={activeView === 'wizard' ? 'company-nav active' : 'company-nav'} onClick={() => navigate('wizard')}>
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
                  onClick={() => navigate(item.id)}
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

        <button type="button" className="ws-drawer-signout" onClick={onSignOut}>
          Sign out ({user.full_name})
        </button>
      </aside>

      <main className="company-main">
        {activeView === 'overview' ? (
          <OverviewDashboard user={user} onNavigate={navigate} />
        ) : activeView === 'wizard' ? (
          <RegistrationWizard
            user={user}
            company={company}
            profile={profile}
            onCompanyChange={setCompany}
            onProfileChange={setProfile}
          />
        ) : activeView.startsWith('indents-') ? (
          <IndentManagement
            view={activeView as IndentViewId}
            user={user}
            onNavigate={(v) => navigate(v)}
            onNotify={onNotify}
          />
        ) : activeView === 'matching' ? (
          <MatchmakingPanel />
        ) : activeView === 'ledger' ? (
          <LedgerPanel />
        ) : activeModule ? (
          <ModuleWorkspace moduleDef={activeModule} />
        ) : (
          <OverviewDashboard user={user} onNavigate={navigate} />
        )}

        <footer className="company-footer">
          ATTHA.AI · MANUFACTURING, CONNECTED <span>Your data is visible only to authorized workspace members.</span>
        </footer>
      </main>
    </div>
  );
}
