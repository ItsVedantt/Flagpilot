import React, { useId, useMemo, useState } from 'react';
import {
  History,
  Search,
  CheckCircle2,
  XCircle,
  Lock,
  ScanEye,
  Activity,
  RotateCcw,
  OctagonAlert,
  ShieldAlert,
} from 'lucide-react';
import { EmptyState, LoadingPanel } from '../ui/StateBanner';
import { StatusBadge } from '../ui/StatusBadge';
import { formatDateTime, formatRelativeTime } from '../../utils/flagUtils';

function parseAuditState(jsonText) {
  if (!jsonText) return null;
  try {
    return JSON.parse(jsonText);
  } catch {
    return null;
  }
}

function formatStateSummary(stateObj) {
  if (!stateObj) return null;
  if (stateObj.present === false) return 'Not present';
  if (stateObj.present === null && stateObj.enabled === null) return 'Unverified';
  const toggle = stateObj.enabled ? 'ON' : 'OFF';
  return stateObj.value ? `${toggle} (${stateObj.value})` : toggle;
}

function getActionMeta(action) {
  if (action === 'RELEASE_APPLIED' || action === 'APPROVAL_APPROVED') {
    return {
      Icon: CheckCircle2,
      badge: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25',
      dot: 'bg-emerald-400',
    };
  }
  if (action === 'RELEASE_ROLLED_BACK') {
    return {
      Icon: RotateCcw,
      badge: 'bg-indigo-500/10 text-indigo-300 border-indigo-500/25',
      dot: 'bg-indigo-400',
    };
  }
  if (action === 'RELEASE_EXECUTION_FAILED' || action === 'ROLLBACK_FAILED') {
    return {
      Icon: OctagonAlert,
      badge: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
      dot: 'bg-rose-400',
    };
  }
  if (action === 'ROLLBACK_CONFLICT_DETECTED' || action === 'PRODUCTION_CONFIRMATION_REQUIRED') {
    return {
      Icon: ShieldAlert,
      badge: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
      dot: 'bg-rose-400',
    };
  }
  if (action === 'APPROVAL_REJECTED') {
    return {
      Icon: XCircle,
      badge: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
      dot: 'bg-rose-400',
    };
  }
  if (action === 'APPROVAL_REQUESTED') {
    return {
      Icon: Lock,
      badge: 'bg-amber-500/10 text-amber-300 border-amber-500/25',
      dot: 'bg-amber-400',
    };
  }
  if (action === 'FLAG_DIFF_INSPECTION') {
    return {
      Icon: ScanEye,
      badge: 'bg-blue-500/10 text-blue-300 border-blue-500/25',
      dot: 'bg-blue-400',
    };
  }
  return {
    Icon: Activity,
    badge: 'bg-indigo-500/10 text-indigo-300 border-indigo-500/25',
    dot: 'bg-indigo-400',
  };
}

export default function AuditTimelineView({ loading, auditLogs = [] }) {
  const [query, setQuery] = useState('');
  const [actionFilter, setActionFilter] = useState('ALL');

  const searchId = useId();
  const actionSelectId = useId();

  const distinctActions = useMemo(
    () => Array.from(new Set(auditLogs.map((l) => l.action))),
    [auditLogs]
  );

  const filteredLogs = useMemo(() => {
    const q = query.trim().toLowerCase();
    return auditLogs.filter((log) => {
      if (actionFilter !== 'ALL' && log.action !== actionFilter) return false;
      if (q) {
        return (
          log.details.toLowerCase().includes(q) ||
          log.user.toLowerCase().includes(q) ||
          log.action.toLowerCase().includes(q) ||
          (log.flag_name || '').toLowerCase().includes(q) ||
          (log.environment || '').toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [auditLogs, query, actionFilter]);

  if (loading && auditLogs.length === 0) {
    return <LoadingPanel label="Loading audit timeline from SQLite..." />;
  }

  return (
    <div className="space-y-5">
      <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-4">
        <search>
          <form onSubmit={(e) => e.preventDefault()} className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
            <div className="md:col-span-8 space-y-1.5">
              <label htmlFor={searchId} className="block text-xs font-medium text-slate-300">
                Search audit events
              </label>
              <div className="relative">
                <Search
                  className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  id={searchId}
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search by flag name, environment, actor, or details..."
                  autoCorrect="off"
                  spellCheck={false}
                  className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100 placeholder-slate-500"
                />
              </div>
            </div>

            <div className="md:col-span-4 space-y-1.5">
              <label htmlFor={actionSelectId} className="block text-xs font-medium text-slate-300">
                Event type
              </label>
              <select
                id={actionSelectId}
                value={actionFilter}
                onChange={(e) => setActionFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100"
              >
                <option value="ALL">All events ({auditLogs.length})</option>
                {distinctActions.map((act) => (
                  <option key={act} value={act}>
                    {act}
                  </option>
                ))}
              </select>
            </div>
          </form>
        </search>
      </div>

      {filteredLogs.length === 0 ? (
        <EmptyState
          icon={History}
          title={auditLogs.length === 0 ? 'Audit trail is empty' : 'No matching audit events'}
          description="Every environment drift inspection, approval submission, verified execution, rollback, and conflict block is recorded chronologically."
          actionLabel={query || actionFilter !== 'ALL' ? 'Clear Filters' : undefined}
          onAction={
            query || actionFilter !== 'ALL'
              ? () => {
                  setQuery('');
                  setActionFilter('ALL');
                }
              : undefined
          }
        />
      ) : (
        <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-6">
          <ol className="space-y-6">
            {filteredLogs.map((log) => {
              const meta = getActionMeta(log.action);
              const Icon = meta.Icon;
              const prevObj = parseAuditState(log.previous_state);
              const nextObj = parseAuditState(log.new_state);

              return (
                <li
                  key={log.id}
                  className="relative pl-7 border-l border-slate-800 last:border-l-transparent pb-1"
                >
                  <span
                    className={`absolute -left-[5px] top-1.5 w-2.5 h-2.5 rounded-full ring-4 ring-[#0D121D] ${meta.dot}`}
                    aria-hidden="true"
                  />

                  <div className="rounded-lg bg-[#080B12] border border-slate-800/90 p-4 space-y-2.5">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span
                          className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-xs font-mono font-medium ${meta.badge}`}
                        >
                          <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                          <span>{log.action}</span>
                        </span>
                        {log.environment && (
                          <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[11px] font-medium text-slate-300 capitalize">
                            {log.environment}
                          </span>
                        )}
                        {log.flag_name && (
                          <code className="text-xs font-mono text-indigo-300">{log.flag_name}</code>
                        )}
                        {log.approval_result && (
                          <StatusBadge status={log.approval_result} />
                        )}
                      </div>

                      <div className="text-xs text-slate-500 tabular-nums shrink-0">
                        <time dateTime={log.timestamp} title={formatDateTime(log.timestamp)}>
                          {formatDateTime(log.timestamp)}
                        </time>
                        <span className="ml-2 text-slate-600">({formatRelativeTime(log.timestamp)})</span>
                      </div>
                    </div>

                    <p className="text-sm text-slate-300 leading-relaxed">{log.details}</p>

                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400 pt-1 border-t border-slate-800/60">
                      <span>
                        Actor: <strong className="text-slate-200">{log.user}</strong>
                      </span>
                      {(prevObj || nextObj) && (
                        <span className="font-mono text-[11px] text-slate-400">
                          {prevObj ? `Prev: ${formatStateSummary(prevObj)}` : ''}
                          {prevObj && nextObj ? ' → ' : ''}
                          {nextObj ? `New: ${formatStateSummary(nextObj)}` : ''}
                        </span>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </div>
  );
}
