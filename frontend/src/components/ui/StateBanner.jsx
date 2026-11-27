import React from 'react';
import { AlertTriangle, RefreshCw, ServerCrash, Inbox } from 'lucide-react';

export function LoadingPanel({ label = 'Loading telemetry from FlagPilot backend...' }) {
  return (
    <div
      className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-10 flex flex-col items-center justify-center gap-3 text-center"
      role="status"
      aria-live="polite"
    >
      <RefreshCw className="w-6 h-6 text-indigo-400 animate-spin" aria-hidden="true" />
      <p className="text-sm text-slate-300 font-medium">{label}</p>
    </div>
  );
}

export function ErrorBanner({ title = 'Backend Connection Error', message, onRetry }) {
  return (
    <div
      role="alert"
      className="rounded-xl bg-rose-950/30 border border-rose-500/30 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
    >
      <div className="flex items-start gap-3">
        <ServerCrash className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
        <div className="text-sm">
          <p className="font-semibold text-rose-200">{title}</p>
          <p className="text-xs text-rose-200/80 mt-0.5">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/30 text-xs font-medium text-rose-200 transition-colors shrink-0"
        >
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Retry</span>
        </button>
      )}
    </div>
  );
}

export function FlagsmithOfflineBanner({ healthInfo, overallSafety, onOpenSettings }) {
  const isUnreachable = Boolean(healthInfo && !healthInfo.reachable);
  const isIncomplete = Boolean(
    healthInfo?.reachable && overallSafety && overallSafety.fetch_complete === false
  );
  if (!isUnreachable && !isIncomplete) return null;

  return (
    <div
      role="status"
      className="rounded-xl bg-amber-950/20 border border-amber-500/30 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
        <div className="text-xs space-y-1">
          <p className="text-sm font-medium text-amber-200">
            {isUnreachable
              ? `Self-hosted Flagsmith instance is unreachable (${healthInfo.url})`
              : `Incomplete Flagsmith telemetry (${(overallSafety.incomplete_environments || []).join(', ') || 'missing env keys'})`}
          </p>
          <p className="text-amber-200/75">
            {isUnreachable
              ? healthInfo.error || 'Start the Docker Compose stack in docker/ and configure keys in backend/.env.'
              : overallSafety.plain_english_explanation ||
                'Configure all environment keys in backend/.env so all three environments can be verified.'}
          </p>
        </div>
      </div>
      {onOpenSettings && (
        <button
          type="button"
          onClick={onOpenSettings}
          className="px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/30 text-xs font-medium text-amber-200 transition-colors shrink-0"
        >
          Check Connection Settings
        </button>
      )}
    </div>
  );
}

export function EmptyState({ icon: Icon = Inbox, title, description, actionLabel, onAction }) {
  return (
    <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-10 text-center flex flex-col items-center gap-3">
      <div className="w-11 h-11 rounded-xl bg-slate-900 border border-slate-800 flex items-center justify-center text-slate-400">
        <Icon className="w-5 h-5" aria-hidden="true" />
      </div>
      <div className="max-w-md space-y-1">
        <p className="text-sm font-semibold text-slate-200">{title}</p>
        {description && <p className="text-xs text-slate-400 leading-relaxed">{description}</p>}
      </div>
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-1 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white transition-colors"
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}
