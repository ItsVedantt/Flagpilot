import React from 'react';
import {
  Flag,
  Power,
  AlertTriangle,
  Lock,
  ArrowRight,
  CheckCircle2,
  XCircle,
  Clock,
  GitCompareArrows,
} from 'lucide-react';
import MetricCard from '../ui/MetricCard';
import { StatusBadge } from '../ui/StatusBadge';
import { EmptyState, FlagsmithOfflineBanner, LoadingPanel } from '../ui/StateBanner';
import { formatDateTime, formatRelativeTime, getEnvState } from '../../utils/flagUtils';

export default function OverviewView({
  loading,
  comparison,
  environments = [],
  approvals = [],
  auditLogs = [],
  onNavigate,
  onStagePromotion,
}) {
  if (loading && !comparison) {
    return <LoadingPanel label="Loading live dashboard metrics from backend..." />;
  }

  const comparisons = comparison?.comparisons || [];
  const totalFlags = comparison?.flags_detected_count ?? comparisons.length;

  // Real enabled counts per environment derived directly from fetched comparison items
  const enabledCounts = {
    development: comparisons.filter((f) => getEnvState(f, 'development').enabled === true).length,
    staging: comparisons.filter((f) => getEnvState(f, 'staging').enabled === true).length,
    production: comparisons.filter((f) => getEnvState(f, 'production').enabled === true).length,
  };

  const criticalCount =
    comparison?.summary?.critical_drift ??
    comparisons.filter((f) => f.drift_status === 'CRITICAL_DRIFT').length;
  const warningCount =
    comparison?.summary?.warning ??
    comparisons.filter((f) => f.drift_status === 'WARNING').length;
  const totalMismatches = criticalCount + warningCount;

  const pendingApprovals = approvals.filter((a) => a.status === 'PENDING');
  const mismatchedFlags = comparisons.filter((f) => f.drift_status !== 'MATCH').slice(0, 5);
  const recentAuditItems = auditLogs.slice(0, 6);

  return (
    <div className="space-y-6">
      <FlagsmithOfflineBanner
        healthInfo={comparison?.flagsmith_health}
        overallSafety={comparison?.overall_safety}
        onOpenSettings={() => onNavigate('settings')}
      />

      {/* Primary KPI Row */}
      <section aria-label="Key Metrics" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <MetricCard
          label="Total Flags"
          value={totalFlags}
          subtext={
            comparison?.project?.name
              ? `Project: ${comparison.project.name}`
              : 'Across Flagsmith environments'
          }
          icon={Flag}
          accent="indigo"
          loading={loading}
        />
        <MetricCard
          label="Enabled in Prod"
          value={enabledCounts.production}
          subtext={`Dev: ${enabledCounts.development} · Staging: ${enabledCounts.staging}`}
          icon={Power}
          accent="blue"
          loading={loading}
        />
        <MetricCard
          label="Environment Mismatches"
          value={totalMismatches}
          subtext={`${criticalCount} critical · ${warningCount} warnings`}
          icon={AlertTriangle}
          accent={criticalCount > 0 ? 'rose' : totalMismatches > 0 ? 'amber' : 'emerald'}
          loading={loading}
        />
        <MetricCard
          label="Pending Approvals"
          value={pendingApprovals.length}
          subtext={`${approvals.length} total recorded requests`}
          icon={Lock}
          accent={pendingApprovals.length > 0 ? 'amber' : 'emerald'}
          loading={loading}
        />
      </section>

      {/* Environment Connectivity Strip */}
      <section aria-label="Environment Status" className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {environments.map((env) => (
          <div
            key={env.id}
            className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-4 flex flex-col justify-between gap-3"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-100">{env.name}</h2>
                <p className="text-xs text-slate-400 mt-0.5">{env.description}</p>
              </div>
              {env.reachable ? (
                <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/25 text-xs font-medium text-emerald-300 shrink-0">
                  <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Online</span>
                </span>
              ) : env.configured ? (
                <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-rose-500/10 border border-rose-500/25 text-xs font-medium text-rose-300 shrink-0">
                  <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Error</span>
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-xs font-medium text-slate-300 shrink-0">
                  <Clock className="w-3.5 h-3.5 text-slate-400" aria-hidden="true" />
                  <span>Unconfigured</span>
                </span>
              )}
            </div>

            <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between text-xs">
              <span className="text-slate-400">
                Flags read: <strong className="text-slate-200 tabular-nums">{env.flag_count}</strong>
              </span>
              <span className="font-mono text-[11px] text-slate-500">
                {env.use_v2_feature_versioning === true
                  ? 'Versioning v2'
                  : env.use_v2_feature_versioning === false
                  ? 'Versioning v1'
                  : env.source}
              </span>
            </div>

            {env.error && (
              <p className="text-[11px] text-rose-300 bg-rose-950/30 border border-rose-500/25 rounded-lg p-2 break-words">
                {env.error}
              </p>
            )}
          </div>
        ))}
      </section>

      {/* Main Split Grid: Mismatches + Recent Changes */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Environment Mismatches Spotlight */}
        <section className="lg:col-span-7 rounded-xl bg-[#0D121D] border border-slate-800/90 flex flex-col">
          <div className="px-5 py-4 border-b border-slate-800/80 flex items-center justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Detected Environment Mismatches</h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Flags with parity differences between Development, Staging, and Production
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('matrix')}
              className="inline-flex items-center gap-1 text-xs font-medium text-indigo-400 hover:text-indigo-300 shrink-0"
            >
              <span>Full Matrix</span>
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>

          <div className="p-5 flex-1">
            {mismatchedFlags.length === 0 ? (
              <EmptyState
                icon={GitCompareArrows}
                title={
                  totalFlags === 0
                    ? 'No flags loaded from Flagsmith'
                    : 'All discovered flags are synchronized'
                }
                description={
                  totalFlags === 0
                    ? 'Connect your self-hosted Flagsmith instance in Settings to start monitoring live cross-environment parity.'
                    : 'Development, Staging, and Production feature states match across all discovered flags.'
                }
                actionLabel={totalFlags === 0 ? 'Configure Connection' : undefined}
                onAction={totalFlags === 0 ? () => onNavigate('settings') : undefined}
              />
            ) : (
              <ul className="divide-y divide-slate-800/70">
                {mismatchedFlags.map((flag) => (
                  <li key={flag.flag_name} className="py-3.5 first:pt-0 last:pb-0 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <code className="text-sm font-mono font-medium text-slate-100">
                          {flag.flag_name}
                        </code>
                        <StatusBadge status={flag.drift_status} />
                      </div>
                      <p className="text-xs text-slate-400 truncate">
                        {flag.drift_reasons?.[0] || flag.recommendation}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        onStagePromotion({
                          flag_name: flag.flag_name,
                          source_env: 'staging',
                          target_env: 'production',
                          proposed_enabled: getEnvState(flag, 'staging').enabled ?? true,
                          proposed_value: getEnvState(flag, 'staging').value || '',
                          reason: flag.recommendation,
                        })
                      }
                      className="px-3 py-1.5 rounded-lg bg-[#121826] hover:bg-slate-800 border border-slate-700/80 text-xs font-medium text-slate-200 transition-colors shrink-0 self-start sm:self-center"
                    >
                      Stage Release
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>

        {/* Recent Changes & Audit Feed */}
        <section className="lg:col-span-5 rounded-xl bg-[#0D121D] border border-slate-800/90 flex flex-col">
          <div className="px-5 py-4 border-b border-slate-800/80 flex items-center justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Recent Changes</h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Latest approval actions and drift inspections
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('audit')}
              className="inline-flex items-center gap-1 text-xs font-medium text-indigo-400 hover:text-indigo-300 shrink-0"
            >
              <span>Audit Logs</span>
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>

          <div className="p-5 flex-1">
            {recentAuditItems.length === 0 ? (
              <EmptyState
                icon={Clock}
                title="No recent events recorded"
                description="Inspections, release requests, and approval decisions will appear here automatically."
              />
            ) : (
              <ol className="space-y-4">
                {recentAuditItems.map((entry) => (
                  <li key={entry.id} className="relative pl-5 border-l border-slate-800 space-y-1">
                    <span
                      className="absolute -left-[5px] top-1.5 w-2.5 h-2.5 rounded-full bg-indigo-500/80 ring-4 ring-[#0D121D]"
                      aria-hidden="true"
                    />
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-medium text-indigo-300">
                        {entry.action}
                      </span>
                      <time
                        dateTime={entry.timestamp}
                        title={formatDateTime(entry.timestamp)}
                        className="text-[11px] text-slate-500 tabular-nums shrink-0"
                      >
                        {formatRelativeTime(entry.timestamp) || formatDateTime(entry.timestamp)}
                      </time>
                    </div>
                    <p className="text-xs text-slate-300 leading-relaxed">{entry.details}</p>
                    <p className="text-[11px] text-slate-500">Actor: {entry.user}</p>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
