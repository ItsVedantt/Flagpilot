import React from 'react';
import { Menu, RefreshCw, Database, Server } from 'lucide-react';
import { formatDateTime } from '../../utils/flagUtils';

const VIEW_METADATA = {
  overview: {
    title: 'Overview',
    subtitle: 'Real-time release posture across Flagsmith environments',
  },
  matrix: {
    title: 'Environment Matrix',
    subtitle: 'Cross-environment feature flag parity and drift inspection',
  },
  diff: {
    title: 'Configuration Diff',
    subtitle: 'Compare source and target environments before promoting changes',
  },
  release: {
    title: 'Release Center',
    subtitle: 'Risk assessments, release previews, and human-in-the-loop approvals',
  },
  advisor: {
    title: 'Release Advisor',
    subtitle: 'Optional read-only AI guidance paired with deterministic safety explanations',
  },
  audit: {
    title: 'Audit Logs',
    subtitle: 'Immutable governance timeline stored in SQLite',
  },
  settings: {
    title: 'Settings',
    subtitle: 'Backend health, Flagsmith connectivity, and credential status',
  },
};

export default function TopBar({
  activeView,
  health,
  lastUpdated,
  loading,
  onRefresh,
  onOpenMobileMenu,
}) {
  const meta = VIEW_METADATA[activeView] || VIEW_METADATA.overview;
  const backendHealthy = health?.status === 'healthy';
  const flagsmithOnline = health?.flagsmith_instance?.reachable;

  return (
    <header className="h-16 border-b border-slate-800/80 bg-[#080B12]/90 backdrop-blur sticky top-0 z-30 px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="lg:hidden p-2 rounded-lg bg-[#0D121D] border border-slate-800 text-slate-300 hover:text-white"
        >
          <Menu className="w-4 h-4" aria-hidden="true" />
        </button>
        <div className="min-w-0">
          <h1 className="text-base sm:text-lg font-semibold text-slate-100 truncate">
            {meta.title}
          </h1>
          <p className="hidden sm:block text-xs text-slate-400 truncate">{meta.subtitle}</p>
        </div>
      </div>

      <div className="flex items-center gap-2.5 shrink-0">
        {/* Backend & SQLite pill */}
        <div className="hidden md:flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-[#0D121D] border border-slate-800 text-xs">
          <span
            className={`w-2 h-2 rounded-full ${backendHealthy ? 'bg-emerald-400' : 'bg-rose-400'}`}
            aria-hidden="true"
          />
          <span className="text-slate-300 font-medium">
            {backendHealthy ? 'API Online' : 'API Offline'}
          </span>
          <span className="text-slate-600" aria-hidden="true">·</span>
          <Database className="w-3.5 h-3.5 text-slate-400" aria-hidden="true" />
          <span className="text-slate-400">{health?.database || 'sqlite'}</span>
        </div>

        {/* Flagsmith pill */}
        <div className="hidden sm:flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-[#0D121D] border border-slate-800 text-xs">
          <Server className="w-3.5 h-3.5 text-slate-400" aria-hidden="true" />
          <span className={flagsmithOnline ? 'text-emerald-300 font-medium' : 'text-amber-300 font-medium'}>
            {flagsmithOnline ? 'Flagsmith 8000' : 'Flagsmith Offline'}
          </span>
        </div>

        {lastUpdated && (
          <span className="hidden xl:inline text-[11px] text-slate-500 tabular-nums">
            Synced {formatDateTime(lastUpdated)}
          </span>
        )}

        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#121826] hover:bg-slate-800 border border-slate-700/80 text-xs font-medium text-slate-200 transition-colors disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
          <span className="hidden sm:inline">{loading ? 'Syncing' : 'Sync'}</span>
        </button>
      </div>
    </header>
  );
}
