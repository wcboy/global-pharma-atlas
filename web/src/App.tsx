import { useState, useEffect } from 'react';
import { apiUrl } from '@/lib/apiBase';
import { DrugProvider } from '@/lib/DrugContext';
import { useDrug } from '@/lib/drugContextValue';
import { LocaleProvider } from '@/lib/i18n';
import { useLocale } from '@/lib/localeContext';
import { Omnibar } from '@/components/Omnibar';
import { MetaContextWidget } from '@/components/MetaContextWidget';
import { CountryYearCoverageWidget } from '@/components/CountryYearCoverageWidget';

import { CountryWidgetRouter } from '@/components/CountryWidgetRouter';
import { ComparatorModule } from '@/components/comparator/ComparatorModule';
import { ClassCompareModule } from '@/components/classcompare/ClassCompareModule';
import { ArchiveModule } from '@/components/archive/ArchiveModule';
import { ExplorerModule } from '@/components/explorer/ExplorerModule';
import { AppErrorBoundary } from '@/components/AppErrorBoundary';
import { PolicyGraphPanel } from './bot050';
import { DEFAULT_BOT050_API_BASE } from './bot050/api/runtime';
import './bot050/styles.css';
import { AgentsPanel } from './bot100';
import {
  PRICE_DB_TAB_LABEL_KEY,
  PRICE_DB_TAB_ORDER,
  type PriceDbTabId,
} from '@/lib/priceDatabaseTabs';
import {
  fetchInformationReleaseItems,
  type InformationReleaseItem,
} from '@/lib/informationReleaseCenter';

// BOT050 backend lives on a separate FastAPI server (port 8050) — distinct
// from BOT003's Flask dashboard (port 5001). Override via VITE_BOT050_API_URL
// in web/.env.development.local when developing against a remote BOT050.
const BOT050_API_BASE =
  (import.meta.env.VITE_BOT050_API_URL as string | undefined)?.trim() ||
  DEFAULT_BOT050_API_BASE;

// BOT100 chat server lives on its own FastAPI port 8100, started via
// `cd backend/bot100 && python -m server.chat_server`. The agents tab in
// the sidebar mounts <AgentsPanel> wired to this base URL. Override via
// VITE_BOT100_API_URL when developing against a remote BOT100 instance.
const BOT100_API_BASE =
  (import.meta.env.VITE_BOT100_API_URL as string | undefined)?.trim() ||
  'http://localhost:8100';

// ── Sidebar ───────────────────────────────────────────────────────
const SideNavBar = ({
  activeModule,
  setActiveModule,
  collapsed,
  setCollapsed,
}: {
  activeModule: string;
  setActiveModule: (id: string) => void;
  collapsed: boolean;
  setCollapsed: (v: boolean) => void;
}) => {
  const { t } = useLocale();

  const modules = [
    { id: 'pricing', icon: 'database', labelKey: 'nav.pricing' },
    { id: 'archive', icon: 'inventory_2', labelKey: 'topnav.archive' },
    { id: 'policygraph', icon: 'account_tree', labelKey: 'nav.policyGraph' },
    { id: 'agents', icon: 'smart_toy', labelKey: 'nav.agents' },
  ];

  const sideW = collapsed ? 'w-20' : 'w-72';

  return (
    <aside
      className={`h-screen ${sideW} fixed left-0 top-0 border-r border-[#b1b3a9]/10 bg-white/30 backdrop-blur-xl flex flex-col py-8 z-50 transition-all duration-300 ease-in-out ${collapsed ? 'px-2' : 'px-4'}`}
    >
      {/* Brand header */}
      <div className={`mb-10 ${collapsed ? 'px-1' : 'px-4'}`}>
        {collapsed ? (
          <div className="flex flex-col items-center gap-1">
            <span className="material-symbols-outlined text-2xl text-[#565e71]">medication</span>
          </div>
        ) : (
          <>
            <h1 className="font-headline text-[22px] italic font-medium leading-tight">{t('app.title')}</h1>
            <LastUpdatedLabel />
          </>
        )}
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-1.5">
        {modules.map((mod) => {
          const isActive = activeModule === mod.id;
          return (
            <button
              key={mod.id}
              onClick={() => setActiveModule(mod.id)}
              title={collapsed ? t(mod.labelKey) : undefined}
              className={`w-full flex items-center gap-3 ${collapsed ? 'justify-center px-2' : 'px-4'} py-3 rounded-full font-medium transition-all duration-200 ease-in-out ${
                isActive
                  ? 'bg-[var(--glass-border)] opacity-100 font-semibold shadow-sm'
                  : 'opacity-60 hover:opacity-100'
              }`}
            >
              <span className="material-symbols-outlined">{mod.icon}</span>
              {!collapsed && <span className="truncate">{t(mod.labelKey)}</span>}
            </button>
          );
        })}
      </nav>

      {/* Footer */}
      <div className="mt-auto pt-8 border-t border-[#b1b3a9]/10 space-y-1">
        <button
          onClick={() => setCollapsed(!collapsed)}
          title={collapsed ? 'Expand' : 'Collapse'}
          className={`w-full flex items-center gap-3 ${collapsed ? 'justify-center' : 'px-4'} py-2 text-[#565e71] opacity-70 hover:opacity-100 transition-colors`}
        >
          <span className="material-symbols-outlined" style={{ transform: collapsed ? 'rotate(180deg)' : 'none', transition: 'transform 0.3s' }}>
            menu_open
          </span>
          {!collapsed && <span className="text-sm font-medium">Collapse</span>}
        </button>
      </div>
    </aside>
  );
};

// ── Dynamic Last Updated label ──────────────────────────────────
function LastUpdatedLabel() {
  const [ts, setTs] = useState<string>('');

  useEffect(() => {
    fetch(apiUrl('/api/last_updated'))
      .then(r => r.json())
      .then(d => {
        if (d.timestamp) {
          // Format: "2026-04-06 04:27" -> "26.04.06 04:27"
          const raw = d.timestamp; // "YYYY-MM-DD HH:MM"
          const parts = raw.split(' ');
          if (parts.length === 2) {
            const [y, m, day] = parts[0].split('-');
            setTs(`${y.slice(2)}.${m}.${day} ${parts[1]}`);
          } else {
            setTs(raw);
          }
        }
      })
      .catch(() => setTs('--'));
  }, []);

  return (
    <p className="text-[10px] font-label text-current opacity-70 tracking-wider uppercase mt-1">
      Last Updated At {ts || '...'}
    </p>
  );
}

// ── Global Top Nav Bar (shared across ALL modules) ──────────────
const GlobalTopBar = ({
  activeModule,
  setActiveModule,
  priceDbTab,
  setPriceDbTab,
  sidebarWidth,
}: {
  activeModule: string;
  setActiveModule: (id: string) => void;
  priceDbTab: PriceDbTabId;
  setPriceDbTab: (id: PriceDbTabId) => void;
  sidebarWidth: string;
}) => {
  const [showNotifications, setShowNotifications] = useState(false);
  const [hasNewMessage, setHasNewMessage] = useState(false);
  const [notifications, setNotifications] = useState<InformationReleaseItem[]>([]);
  const [feedError, setFeedError] = useState(false);
  const { locale, setLocale, t } = useLocale();

  useEffect(() => {
    const ac = new AbortController();
    void (async () => {
      const { items, ok } = await fetchInformationReleaseItems(ac.signal);
      if (ac.signal.aborted) return;
      setNotifications(items);
      setFeedError(!ok);
      setHasNewMessage(ok && items.some((n) => !n.read));
    })();
    return () => ac.abort();
  }, []);

  return (
    <header
      className={`fixed top-0 right-0 z-40 border-b border-[#b1b3a9]/5 transition-all duration-300 bg-[#FDFCF7]/60 backdrop-blur-xl flex justify-between items-center px-8 ${
        activeModule === 'pricing' ? 'min-h-[4.25rem] py-2' : 'h-14'
      }`}
      style={{ width: `calc(100% - ${sidebarWidth})` }}
    >
      {/* Price Data 顶栏：仅 activeModule === pricing 时显示「价格数据库 | 归档」+ 子 tab */}
      {activeModule === 'pricing' ? (
        <div className="flex flex-col items-start gap-1.5 min-w-0 flex-1">
          <nav className="flex flex-wrap items-center gap-6">
            <button
              type="button"
              onClick={() => setActiveModule('pricing')}
              className="font-label tracking-tight text-sm uppercase transition-opacity pb-1 border-b-2 shrink-0 text-[#31332c] border-[#565e71]"
            >
              {t('nav.pricing')}
            </button>
            <button
              type="button"
              onClick={() => setActiveModule('archive')}
              className="font-label tracking-tight text-sm uppercase transition-opacity pb-1 border-b-2 shrink-0 text-[#565e71] opacity-60 hover:text-[#31332c] border-transparent"
            >
              {t('topnav.archive')}
            </button>
          </nav>
          <nav className="flex flex-wrap items-center gap-4 pl-0.5" aria-label={t('nav.pricing')}>
            {PRICE_DB_TAB_ORDER.map((tabId) => {
              const active = priceDbTab === tabId;
              return (
                <button
                  key={tabId}
                  type="button"
                  onClick={() => setPriceDbTab(tabId)}
                  className={`font-label tracking-tight text-[11px] uppercase transition-opacity pb-0.5 border-b-2 ${
                    active
                      ? 'text-[#31332c] border-[#565e71]'
                      : 'text-[#565e71] opacity-55 hover:opacity-90 hover:text-[#31332c] border-transparent'
                  }`}
                >
                  {t(PRICE_DB_TAB_LABEL_KEY[tabId])}
                </button>
              );
            })}
          </nav>
        </div>
      ) : (
        <div className="flex-1 min-w-0" aria-hidden />
      )}

      {/* Right: lang toggle | divider | bell | avatar */}
      <div className="flex items-center gap-3">
        {/* Language toggle */}
        <button
          onClick={() => setLocale(locale === 'en' ? 'zh' : 'en')}
          className="flex items-center gap-1.5 px-2.5 py-1.5 text-[11px] font-mono font-semibold tracking-wider uppercase
                     rounded-lg border border-[#b1b3a9]/20 bg-white/50 hover:bg-white/80
                     text-[#565e71] transition-all duration-200 hover:shadow-sm"
          title={t('sidebar.tooltip.locale')}
        >
          <span className="material-symbols-outlined text-[14px]">translate</span>
          <span>{t('lang.toggle')}</span>
        </button>

        {/* Divider */}
        <div className="w-px h-6 bg-[#b1b3a9]/20" />

        {/* Notifications */}
        <div className="relative">
          <button
            onClick={() => {
              setShowNotifications(!showNotifications);
              setHasNewMessage(false);
            }}
            className="p-2 text-[#565e71] hover:bg-white/40 rounded-full transition-colors flex items-center justify-center relative"
          >
            <span className="material-symbols-outlined">notifications</span>
            {hasNewMessage && (
              <span className="absolute top-1.5 right-1.5 w-2 h-2 bg-red-500 rounded-full border border-white"></span>
            )}
          </button>

          {showNotifications && (
            <div className="absolute right-0 mt-2 w-80 bg-white/95 backdrop-blur-xl border border-[#b1b3a9]/20 shadow-xl rounded-xl overflow-hidden z-50 animate-fade-in">
              <div className="p-4 border-b border-[#b1b3a9]/10 bg-gray-50/50 flex justify-between items-center">
                <h3 className="font-semibold text-sm text-[#31332c]">{t('topnav.notifications')}</h3>
                <span className="text-[10px] text-[#8c8f85] uppercase tracking-wider font-semibold bg-gray-200/50 px-2 py-0.5 rounded-full">
                  {t('topnav.updates')}
                </span>
              </div>
              <div className="max-h-[320px] overflow-y-auto custom-scrollbar bg-white">
                {feedError && notifications.length === 0 ? (
                  <p className="p-4 text-xs text-[#565e71] leading-relaxed">{t('topnav.feedLoadError')}</p>
                ) : notifications.length === 0 ? (
                  <p className="p-4 text-xs text-[#8c8f85]">{t('topnav.feedEmpty')}</p>
                ) : (
                  notifications.map((note) => (
                    <div
                      key={note.id}
                      className="p-4 border-b border-[#b1b3a9]/5 hover:bg-gray-50/80 transition-colors cursor-pointer group"
                    >
                      <div className="flex items-center gap-2 mb-1.5">
                        <span
                          className={`material-symbols-outlined text-[16px] ${note.type === 'system' ? 'text-blue-500' : 'text-emerald-500'}`}
                        >
                          {note.type === 'system' ? 'database' : 'manage_accounts'}
                        </span>
                        <h4 className="text-sm font-semibold text-[#31332c] group-hover:text-blue-600 transition-colors">
                          {note.title}
                        </h4>
                      </div>
                      <p className="text-xs text-[#565e71] mb-2 leading-relaxed opacity-90">{note.message}</p>
                      <div className="flex items-center gap-1">
                        <span className="material-symbols-outlined text-[12px] text-[#8c8f85]">schedule</span>
                        <p className="text-[10.5px] tracking-wide text-[#8c8f85] font-medium">{note.time}</p>
                      </div>
                    </div>
                  ))
                )}
              </div>
              <div className="p-3 text-center bg-gray-50/50 hover:bg-gray-100 transition-colors cursor-pointer border-t border-[#b1b3a9]/10">
                <p className="text-xs font-semibold text-[#565e71]">{t('topnav.viewAll')}</p>
              </div>
            </div>
          )}
        </div>

        {/* User avatar */}
        <button className="p-1 text-[#565e71] hover:bg-white/40 rounded-full transition-colors flex items-center gap-2">
          <span className="material-symbols-outlined">account_circle</span>
        </button>
      </div>
    </header>
  );
};

// ── Pricing Breadcrumb Header ─────────────────────────────────
const PricingBreadcrumbHeader = () => {
  const { drugInfo } = useDrug();
  const label = drugInfo ? drugInfo.generic_name_en : "Acetylsalicylic Acid";
  const desc = drugInfo ? `Compound Analysis for ${drugInfo.atc_code}` : "Compound Analysis & Market Dynamics";

  return (
    <section className="mb-12 animate-fade-in stagger-1 relative z-10 flex justify-between items-start">
      <div className="max-w-2xl">
        <p className="text-xs font-label uppercase tracking-[0.2em] font-semibold text-[color:var(--color-secondary)] mb-3">Primary Compound Focus</p>
        <h2 className="font-headline text-6xl italic font-medium tracking-tight mb-4">{label}</h2>
        <p className="font-body text-base opacity-80 leading-relaxed font-light">{desc}</p>
      </div>
      <div className="glass-card px-6 py-4 flex flex-col items-center justify-center">
        <span className="text-[10px] font-label uppercase tracking-widest opacity-70 mb-1">ATC Code Identifier</span>
        <span className="font-mono text-2xl font-medium tracking-wider">{drugInfo?.atc_code || "N02BA01"}</span>
      </div>
    </section>
  );
};

// ── Pricing Module Canvas (Price Database — Browse tab) ───────
const PricingModuleCanvas = () => {
  return (
    <div className="flex-1 w-full min-h-0 overflow-y-auto custom-scrollbar">
      <main className="pt-8 pb-12 px-10 min-h-screen">
        {/* Global Search Bar */}
        <div className="animate-fade-in stagger-1 mb-8 relative z-50">
          <Omnibar />
        </div>

        <PricingBreadcrumbHeader />

        {/* Bento Grid Layout - Widget Stream */}
        <div className="grid grid-cols-12 gap-6 pb-12 animate-fade-in stagger-2 relative z-10">
          <div className="col-span-4">
            <MetaContextWidget />
          </div>
          <div className="col-span-8">
            <CountryYearCoverageWidget />
          </div>

          {/* Countries widget — full width */}
          <div className="col-span-12 relative mt-4">
            <CountryWidgetRouter />
          </div>
        </div>
      </main>
    </div>
  );
};

// ── App Root ──────────────────────────────────────────────────
function App() {
  const [activeModule, setActiveModule] = useState('pricing');
  const [priceDbTab, setPriceDbTab] = useState<PriceDbTabId>('browse');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  const sidebarWidth = sidebarCollapsed ? '5rem' : '18rem'; // w-20 = 5rem, w-72 = 18rem

  return (
    <AppErrorBoundary label="BOT003 dashboard">
    <LocaleProvider>
      <DrugProvider>
        <div className="flex h-screen w-screen overflow-hidden text-[#31332c] font-body selection:bg-[#dbe2f9] selection:text-[#4a5264]">
          <SideNavBar
            activeModule={activeModule}
            setActiveModule={setActiveModule}
            collapsed={sidebarCollapsed}
            setCollapsed={setSidebarCollapsed}
          />

          {/* Global top bar is always visible — except in PolicyGraph mode,
              where BOT050 ships its own top-of-canvas chrome (CanvasToolbar
              + ChatPanel launcher) and a host top-bar would steal 4rem of
              vertical space, pushing the canvas/toolbar partially out of
              view. The trade-off: language toggle + notifications are
              hidden while in PolicyGraph; they reappear when the user
              navigates back to Pricing/Archive. */}
          {activeModule !== 'policygraph' && (
            <GlobalTopBar
              activeModule={activeModule}
              setActiveModule={setActiveModule}
              priceDbTab={priceDbTab}
              setPriceDbTab={setPriceDbTab}
              sidebarWidth={sidebarWidth}
            />
          )}

          {activeModule === 'pricing' && (
            <div
              className="flex-1 flex flex-col min-h-0 pt-20 transition-all duration-300"
              style={{ paddingLeft: sidebarWidth }}
            >
              {priceDbTab === 'browse' && <PricingModuleCanvas />}
              {priceDbTab === 'explorer' && (
                <div className="flex-1 min-h-0 overflow-hidden">
                  <AppErrorBoundary label="Explorer 3D">
                    <ExplorerModule />
                  </AppErrorBoundary>
                </div>
              )}
              {priceDbTab === 'classcompare' && (
                <div className="flex-1 min-h-0 overflow-hidden">
                  <ClassCompareModule />
                </div>
              )}
              {priceDbTab === 'comparator' && (
                <div className="flex-1 min-h-0 overflow-hidden">
                  <ComparatorModule />
                </div>
              )}
            </div>
          )}
          {activeModule === 'archive' && (
            <div className="flex-1 overflow-y-auto transition-all duration-300" style={{ paddingLeft: sidebarWidth }}>
              <main className="pt-20 pb-12 px-10 min-h-screen">
                <ArchiveModule />
              </main>
            </div>
          )}
          {/* PolicyGraph stays mounted across module switches: the
              ChatPanel inside owns long-running SSE streams (Codex
              extraction, agent turns) that React would otherwise tear
              down on conditional unmount, dropping the user's in-flight
              work. We only toggle visibility — the BOT050 Zustand store,
              SSE connections, and ChatPanel state survive. Sibling
              modules (pricing/archive/agents) still mount lazily; they
              don't have the same long-lived stream lifecycle. */}
          <div
            hidden={activeModule !== 'policygraph'}
            aria-hidden={activeModule !== 'policygraph'}
            className="transition-all duration-300"
            style={{
              position: 'absolute',
              top: 0,
              left: sidebarWidth,
              right: 0,
              bottom: 0,
              display: activeModule === 'policygraph' ? undefined : 'none',
            }}
          >
            <AppErrorBoundary label="Policy Graph (BOT050)">
              <PolicyGraphPanel apiBaseUrl={BOT050_API_BASE} />
            </AppErrorBoundary>
          </div>
          {activeModule === 'agents' && (
            // BOT100 AgentsPanel — agentic chat surface backed by Xiaomi
            // MiMo / GLM via the chat_server FastAPI on port 8100. Same
            // host-slot pattern as PolicyGraphPanel: explicit absolute
            // sizing offset by sidebarWidth so the panel owns its own
            // coordinate space and the global top-bar doesn't steal
            // vertical room from the chat thread.
            <div
              className="transition-all duration-300"
              style={{
                position: 'absolute',
                top: '3.5rem',
                left: sidebarWidth,
                right: 0,
                bottom: 0,
              }}
            >
              <AppErrorBoundary label="Agents (BOT100)">
                <AgentsPanel apiBaseUrl={BOT100_API_BASE} />
              </AppErrorBoundary>
            </div>
          )}
        </div>
      </DrugProvider>
    </LocaleProvider>
    </AppErrorBoundary>
  );
}

export default App;
