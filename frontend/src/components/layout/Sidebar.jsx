import React from 'react';
import {
  LayoutDashboard,
  Layers,
  GitCompareArrows,
  ShieldCheck,
  Sparkles,
  History,
  Settings,
  X,
} from 'lucide-react';

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'matrix', label: 'Environment Matrix', icon: Layers },
  { id: 'diff', label: 'Configuration Diff', icon: GitCompareArrows },
  { id: 'release', label: 'Release Center', icon: ShieldCheck },
  { id: 'advisor', label: 'Release Advisor', icon: Sparkles },
  { id: 'audit', label: 'Audit Logs', icon: History },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export default function Sidebar({
  activeView,
  onNavigate,
  pendingApprovalsCount = 0,
  projectName,
  flagsmithReachable,
  mobileOpen,
  onCloseMobile,
}) {
  const renderNavContent = () => (
    <div className="flex flex-col h-full">
      {/* Brand header */}
      <div className="h-16 px-5 border-b border-slate-800/80 flex items-center justify-between">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-lg bg-indigo-600/90 border border-indigo-400/30 flex items-center justify-center shrink-0">
            <ShieldCheck className="w-4 h-4 text-white" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <span className="block text-sm font-semibold tracking-tight text-slate-100">FlagPilot</span>
            <span className="block text-[11px] text-slate-400 truncate">
              {projectName || 'Release Control'}
            </span>
          </div>
        </div>
        {mobileOpen && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
            className="lg:hidden p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        )}
      </div>

      {/* Primary Navigation */}
      <nav aria-label="Primary" className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const isCurrent = activeView === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                onNavigate(item.id);
                onCloseMobile?.();
              }}
              aria-current={isCurrent ? 'page' : undefined}
              className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                isCurrent
                  ? 'bg-indigo-500/12 text-indigo-300 border border-indigo-500/25'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 border border-transparent'
              }`}
            >
              <span className="flex items-center gap-2.5 min-w-0">
                <Icon
                  className={`w-4 h-4 shrink-0 ${isCurrent ? 'text-indigo-400' : 'text-slate-500'}`}
                  aria-hidden="true"
                />
                <span className="truncate">{item.label}</span>
              </span>
              {item.id === 'release' && pendingApprovalsCount > 0 && (
                <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-[11px] font-semibold text-amber-300 tabular-nums">
                  {pendingApprovalsCount}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Flagsmith connection footer */}
      <div className="p-4 border-t border-slate-800/80 space-y-2">
        <div className="rounded-lg bg-[#080B12] border border-slate-800/90 px-3 py-2.5 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-slate-400 font-medium">Flagsmith</span>
            <span className="inline-flex items-center gap-1.5 font-medium">
              <span
                className={`w-2 h-2 rounded-full ${
                  flagsmithReachable ? 'bg-emerald-400' : 'bg-amber-400'
                }`}
                aria-hidden="true"
              />
              <span className={flagsmithReachable ? 'text-emerald-300' : 'text-amber-300'}>
                {flagsmithReachable ? 'Connected' : 'Disconnected'}
              </span>
            </span>
          </div>
          <p className="text-[11px] text-slate-500 mt-1 truncate">Self-hosted · Port 8000</p>
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside className="hidden lg:flex lg:w-64 lg:flex-col lg:fixed lg:inset-y-0 bg-[#0D121D] border-r border-slate-800/80">
        {renderNavContent()}
      </aside>

      {/* Mobile slide-over navigation */}
      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative w-68 max-w-[85vw] bg-[#0D121D] border-r border-slate-800 z-10 flex flex-col">
            {renderNavContent()}
          </aside>
        </div>
      )}
    </>
  );
}
