import React, { useEffect, useState } from 'react';
import { NavLink, Outlet, useNavigate, useParams } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Building2,
  Database,
  FileSearch,
  Gauge,
  KeyRound,
  LifeBuoy,
  Lock,
  LogOut,
  Menu,
  Moon,
  Search,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Users,
  X,
} from 'lucide-react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import { useTheme } from '../context/ThemeContext';
import { BrandMark, StatusChip } from './Primitives';
import { StepUpModal } from './StepUpModal';

interface NavItem {
  to: string;
  label: string;
  module: string;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_GROUPS: Array<{ title: string; items: NavItem[] }> = [
  {
    title: 'Command',
    items: [
      { to: '/overview', label: 'Overview', module: 'overview', icon: Gauge },
      { to: '/tenants', label: 'Tenants', module: 'tenants', icon: Building2 },
      { to: '/users-staff', label: 'Users & Staff', module: 'users_staff', icon: Users },
    ],
  },
  {
    title: 'Commercial',
    items: [
      { to: '/usage-cogs', label: 'Usage & COGS', module: 'usage_cogs', icon: BarChart3 },
    ],
  },
  {
    title: 'Operations',
    items: [
      { to: '/config', label: 'Platform Config', module: 'config', icon: Settings2 },
      { to: '/kb-ops', label: 'KB & Ingestion Ops', module: 'kb_ops', icon: Database },
      { to: '/observability', label: 'Infra & Alerts', module: 'observability', icon: Activity },
    ],
  },
  {
    title: 'Trust & Governance',
    items: [
      { to: '/security', label: 'Security & Compliance', module: 'security_compliance', icon: ShieldCheck },
      { to: '/audit', label: 'Audit & Break-Glass', module: 'audit_log', icon: FileSearch },
      { to: '/keys-webhooks', label: 'API Keys & Webhooks', module: 'keys_webhooks', icon: KeyRound },
      { to: '/abuse', label: 'Abuse & Fraud', module: 'abuse_fraud', icon: ShieldAlert },
    ],
  },
  {
    title: 'Growth & Care',
    items: [
      { to: '/support', label: 'Support Tools', module: 'support_tools', icon: LifeBuoy },
      { to: '/analytics', label: 'Product Analytics', module: 'analytics', icon: BarChart3 },
    ],
  },
];

export const AdminShell: React.FC = () => {
  const { staff, canRead, logout, setStepUpOpen } = useAdminAuth();
  const { theme, toggleTheme } = useTheme();
  const { tenantId } = useParams();
  const navigate = useNavigate();

  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQ, setSearchQ] = useState('');
  const [searchResult, setSearchResult] = useState<{
    tenants: Array<{ id: string; name: string; status: string }>;
    users: Array<{ id: string; email: string; tenant_id: string }>;
    knowledge_bases: Array<{ id: string; name: string; tenant_id: string }>;
    tickets?: Array<{ id: string; ticket_number: string; subject: string; status: string; tenant_id: string }>;
  } | null>(null);
  const [tenantBanner, setTenantBanner] = useState<{ name: string; status: string; tier: string } | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => {
    if (!tenantId) {
      setTenantBanner(null);
      return;
    }
    adminApi
      .get(`/admin/tenants/${tenantId}`)
      .then((res) => {
        const s = res.data.summary;
        setTenantBanner({ name: s.name, status: s.status, tier: s.isolation_tier });
      })
      .catch(() => setTenantBanner(null));
  }, [tenantId]);

  useEffect(() => {
    if (!searchOpen || searchQ.trim().length < 2) {
      setSearchResult(null);
      return;
    }
    const handle = setTimeout(() => {
      adminApi
        .get('/admin/support/search', { params: { q: searchQ.trim() } })
        .then((res) => setSearchResult(res.data))
        .catch(() => setSearchResult(null));
    }, 180);
    return () => clearTimeout(handle);
  }, [searchOpen, searchQ]);

  const stepUpActive = Boolean(
    staff?.step_up_valid_until && new Date(staff.step_up_valid_until).getTime() > Date.now()
  );

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-[#eeece7] dark:bg-[#111115] border-r border-[#d9d9dd] dark:border-[#2c2c35]">
      <div className="p-4 overflow-y-auto space-y-5">
        <div className="flex items-center justify-between px-2 pt-1">
          <div className="flex items-center gap-2.5">
            <BrandMark className="w-6 h-6" />
            <div>
              <div className="font-display text-sm font-normal tracking-[-0.01em] text-[#17171c] dark:text-white">
                GlobalChatbot
              </div>
              <div className="font-mono text-[10px] uppercase tracking-[0.04em] text-[#003c33] dark:text-[#edfce9]">
                Platform Console
              </div>
            </div>
          </div>
          <button
            type="button"
            className="lg:hidden p-1 text-[#616161]"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <nav className="space-y-4" aria-label="Super Admin navigation">
          {NAV_GROUPS.map((group) => {
            const visibleItems = group.items.filter(
              (item) =>
                canRead(item.module) ||
                (item.module === 'audit_log' && canRead('security_compliance'))
            );
            if (visibleItems.length === 0) return null;
            return (
              <div key={group.title}>
                <div className="px-2.5 mb-1 font-mono text-[10px] uppercase tracking-[0.04em] text-[#616161] dark:text-[#93939f]">
                  {group.title}
                </div>
                <div className="space-y-0.5">
                  {visibleItems.map((item) => {
                    const Icon = item.icon;
                    return (
                      <NavLink
                        key={item.to}
                        to={item.to}
                        onClick={() => setMobileNavOpen(false)}
                        className={({ isActive }) =>
                          `flex items-center gap-2.5 rounded-[8px] px-2.5 py-2 text-[13px] transition-colors ${
                            isActive
                              ? 'bg-[#003c33] text-white font-medium'
                              : 'text-[#212121] dark:text-[#d9d9dd] hover:bg-white/70 dark:hover:bg-[#1b1b22]'
                          }`
                        }
                      >
                        <Icon className="w-4 h-4 flex-shrink-0" />
                        <span className="truncate">{item.label}</span>
                      </NavLink>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>
      </div>

      <div className="p-3 border-t border-[#d9d9dd] dark:border-[#2c2c35] bg-white/50 dark:bg-[#17171c] space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate text-xs font-medium text-[#17171c] dark:text-white">
              {staff?.name}
            </div>
            <div className="truncate font-mono text-[10px] text-[#616161] dark:text-[#93939f]">
              {staff?.email}
            </div>
          </div>
          <span className="rounded-[30px] bg-[#003c33] text-[#edfce9] px-2 py-0.5 font-mono text-[10px] uppercase">
            {staff?.role_id}
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 pt-1">
          <button
            type="button"
            onClick={toggleTheme}
            className="inline-flex items-center gap-1.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#1b1b22] px-2.5 py-1 text-[11px]"
          >
            {theme === 'dark' ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
            <span>{theme === 'dark' ? 'Light' : 'Dark'}</span>
          </button>

          <button
            type="button"
            onClick={logout}
            className="inline-flex items-center gap-1 rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#1b1b22] px-2.5 py-1 text-[11px] hover:border-[#b30000] hover:text-[#b30000]"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Sign out</span>
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen h-[100dvh] w-full overflow-hidden bg-white dark:bg-[#17171c] text-[#212121] dark:text-[#f2f2f2]">
      {/* Desktop Rail */}
      <aside className="hidden lg:block w-64 flex-shrink-0 h-full">{sidebarContent}</aside>

      {/* Mobile Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="w-64 h-full z-10">{sidebarContent}</div>
          <div className="flex-1 bg-black/40" onClick={() => setMobileNavOpen(false)} />
        </div>
      )}

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden">
        {/* Top Utility & Context Bar */}
        <header className="flex-shrink-0 border-b border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#17171c]">
          <div className="flex items-center justify-between gap-3 px-4 sm:px-6 h-14">
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setMobileNavOpen(true)}
                className="lg:hidden rounded-[6px] border border-[#d9d9dd] dark:border-[#363640] p-1.5"
                aria-label="Open navigation"
              >
                <Menu className="w-4 h-4" />
              </button>

              {tenantId && tenantBanner ? (
                <div className="flex items-center gap-2.5 min-w-0">
                  <button
                    type="button"
                    onClick={() => navigate('/tenants')}
                    className="text-xs text-[#1863dc] hover:underline whitespace-nowrap"
                  >
                    Tenants
                  </button>
                  <span className="text-[#93939f]">/</span>
                  <span className="truncate text-sm font-medium text-[#17171c] dark:text-white">
                    {tenantBanner.name}
                  </span>
                  <code className="hidden sm:inline font-mono text-[11px] text-[#616161] dark:text-[#93939f] bg-[#eeece7] dark:bg-[#222229] px-2 py-0.5 rounded-[4px]">
                    {tenantId}
                  </code>
                  <StatusChip status={tenantBanner.status} />
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setSearchOpen(true)}
                  className="inline-flex items-center gap-2 rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] bg-[#eeece7]/60 dark:bg-[#222229] px-3.5 py-1.5 text-xs text-[#616161] dark:text-[#93939f] hover:border-[#17171c]"
                >
                  <Search className="w-3.5 h-3.5" />
                  <span>Jump to tenant, user, KB, trace...</span>
                  <kbd className="hidden sm:inline font-mono text-[10px] px-1.5 py-0.5 rounded bg-white dark:bg-[#17171c] border border-[#d9d9dd] dark:border-[#363640]">
                    ⌘K
                  </kbd>
                </button>
              )}
            </div>

            <div className="flex items-center gap-2 flex-shrink-0">
              <button
                type="button"
                onClick={() => setStepUpOpen(true)}
                className={`inline-flex items-center gap-1.5 rounded-[30px] border px-3 py-1 font-mono text-[11px] ${
                  stepUpActive
                    ? 'bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] border-[#003c33]/30'
                    : 'bg-white dark:bg-[#1b1b22] text-[#616161] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#363640] hover:border-[#17171c]'
                }`}
              >
                <Lock className="w-3 h-3" />
                <span>{stepUpActive ? 'Step-Up Verified' : 'Step-Up Auth'}</span>
              </button>

              {staff?.assigned_tenant_ids && (
                <span className="hidden md:inline-flex items-center gap-1 rounded-[30px] border border-[#ff7759] bg-[#ffad9b]/20 px-2.5 py-1 font-mono text-[10px] text-[#17171c] dark:text-[#ffad9b]">
                  <AlertTriangle className="w-3 h-3 text-[#ff7759]" />
                  <span>Scoped ({staff.assigned_tenant_ids.length} tenants)</span>
                </span>
              )}
            </div>
          </div>
        </header>

        {/* Workspace Scroll Container */}
        <main className="flex-1 overflow-y-auto px-4 sm:px-8 py-6">
          <div className="mx-auto max-w-7xl">
            <Outlet />
          </div>
        </main>
      </div>

      {/* Global Search Palette */}
      {searchOpen && (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 pt-20 p-4"
          onClick={() => setSearchOpen(false)}
        >
          <div
            className="w-full max-w-xl rounded-[16px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-4 shadow-[0_24px_48px_rgba(0,0,0,0.2)]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2 border-b border-[#e5e7eb] dark:border-[#2c2c35] pb-3">
              <Search className="w-4 h-4 text-[#616161]" />
              <input
                autoFocus
                type="text"
                value={searchQ}
                onChange={(e) => setSearchQ(e.target.value)}
                placeholder="Search tenants, emails, KB IDs, trace IDs, wk_ prefixes..."
                className="flex-1 bg-transparent text-sm focus:outline-none"
              />
              <button type="button" onClick={() => setSearchOpen(false)} className="text-xs text-[#616161]">
                Esc
              </button>
            </div>
            <div className="mt-3 max-h-80 overflow-y-auto space-y-3 text-xs">
              {!searchResult && (
                <p className="py-4 text-center text-[#616161]">Type at least 2 characters to search across the fleet.</p>
              )}
              {searchResult && (
                <>
                  {searchResult.tenants.map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => {
                        setSearchOpen(false);
                        navigate(`/tenants/${t.id}`);
                      }}
                      className="w-full flex items-center justify-between rounded-[6px] px-3 py-2 hover:bg-[#eeece7] dark:hover:bg-[#222229] text-left"
                    >
                      <div>
                        <span className="font-medium">{t.name}</span>
                        <span className="ml-2 font-mono text-[11px] text-[#616161]">{t.id}</span>
                      </div>
                      <StatusChip status={t.status} />
                    </button>
                  ))}
                  {searchResult.users.map((u) => (
                    <button
                      key={u.id}
                      type="button"
                      onClick={() => {
                        setSearchOpen(false);
                        navigate(`/tenants/${u.tenant_id}/users`);
                      }}
                      className="w-full flex items-center justify-between rounded-[6px] px-3 py-2 hover:bg-[#eeece7] dark:hover:bg-[#222229] text-left"
                    >
                      <span>User: {u.email}</span>
                      <span className="font-mono text-[11px] text-[#616161]">{u.tenant_id}</span>
                    </button>
                  ))}
                  {searchResult.knowledge_bases.map((k) => (
                    <button
                      key={k.id}
                      type="button"
                      onClick={() => {
                        setSearchOpen(false);
                        navigate(`/tenants/${k.tenant_id}/kbs`);
                      }}
                      className="w-full flex items-center justify-between rounded-[6px] px-3 py-2 hover:bg-[#eeece7] dark:hover:bg-[#222229] text-left"
                    >
                      <span>KB: {k.name}</span>
                      <span className="font-mono text-[11px] text-[#616161]">{k.id}</span>
                    </button>
                  ))}
                  {(searchResult.tickets || []).map((tk) => (
                    <button
                      key={tk.id}
                      type="button"
                      onClick={() => {
                        setSearchOpen(false);
                        navigate('/support');
                      }}
                      className="w-full flex items-center justify-between rounded-[6px] px-3 py-2 hover:bg-[#eeece7] dark:hover:bg-[#222229] text-left"
                    >
                      <div>
                        <span className="font-mono text-[11px] text-[#003c33] dark:text-[#edfce9]">{tk.ticket_number}</span>
                        <span className="ml-2">{tk.subject}</span>
                      </div>
                      <StatusChip status={tk.status} />
                    </button>
                  ))}
                </>
              )}
            </div>
          </div>
        </div>
      )}

      <StepUpModal />
    </div>
  );
};
