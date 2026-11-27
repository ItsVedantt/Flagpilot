import React, { useId, useMemo, useState } from 'react';
import { Search, Filter, GitBranch, ShieldAlert, ArrowUpRight, Layers } from 'lucide-react';
import { FlagStatePill, StatusBadge } from '../ui/StatusBadge';
import { EmptyState, FlagsmithOfflineBanner, LoadingPanel } from '../ui/StateBanner';
import { getEnvState } from '../../utils/flagUtils';

export default function EnvironmentMatrixView({
  loading,
  comparison,
  onNavigate,
  onStagePromotion,
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [envFocus, setEnvFocus] = useState('ALL'); // ALL | development | staging | production
  const [stateFilter, setStateFilter] = useState('ALL'); // ALL | ENABLED | DISABLED

  const captionId = useId();
  const searchId = useId();
  const statusSelectId = useId();
  const stateSelectId = useId();

  const comparisons = useMemo(() => comparison?.comparisons || [], [comparison]);

  const filteredFlags = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return comparisons.filter((flag) => {
      if (query) {
        const matchesName = flag.flag_name.toLowerCase().includes(query);
        const matchesDesc = (flag.description || '').toLowerCase().includes(query);
        if (!matchesName && !matchesDesc) return false;
      }

      if (statusFilter !== 'ALL' && flag.drift_status !== statusFilter) {
        return false;
      }

      if (stateFilter !== 'ALL') {
        const envsToCheck =
          envFocus === 'ALL' ? ['development', 'staging', 'production'] : [envFocus];
        const wantsEnabled = stateFilter === 'ENABLED';
        const hasMatchingState = envsToCheck.some(
          (envId) => getEnvState(flag, envId).enabled === wantsEnabled
        );
        if (!hasMatchingState) return false;
      }

      return true;
    });
  }, [comparisons, searchQuery, statusFilter, envFocus, stateFilter]);

  if (loading && !comparison) {
    return <LoadingPanel label="Fetching cross-environment flag states..." />;
  }

  const showDev = envFocus === 'ALL' || envFocus === 'development';
  const showStaging = envFocus === 'ALL' || envFocus === 'staging';
  const showProd = envFocus === 'ALL' || envFocus === 'production';

  return (
    <div className="space-y-5">
      <FlagsmithOfflineBanner
        healthInfo={comparison?.flagsmith_health}
        overallSafety={comparison?.overall_safety}
        onOpenSettings={() => onNavigate('settings')}
      />

      {/* Filter & Search Toolbar */}
      <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-4 space-y-4">
        <search>
          <form
            onSubmit={(e) => e.preventDefault()}
            className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end"
          >
            {/* Flag Search */}
            <div className="md:col-span-4 space-y-1.5">
              <label htmlFor={searchId} className="block text-xs font-medium text-slate-300">
                Search flags
              </label>
              <div className="relative">
                <Search
                  className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  id={searchId}
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter by flag key or description..."
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100 placeholder-slate-500"
                />
              </div>
            </div>

            {/* Drift Status Filter */}
            <div className="md:col-span-3 space-y-1.5">
              <label htmlFor={statusSelectId} className="block text-xs font-medium text-slate-300">
                Drift status
              </label>
              <select
                id={statusSelectId}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100"
              >
                <option value="ALL">All statuses ({comparisons.length})</option>
                <option value="CRITICAL_DRIFT">Critical Drift</option>
                <option value="WARNING">Drift Warning</option>
                <option value="UNKNOWN">Unknown / Unverified</option>
                <option value="MATCH">In Sync</option>
              </select>
            </div>

            {/* State Filter */}
            <div className="md:col-span-2 space-y-1.5">
              <label htmlFor={stateSelectId} className="block text-xs font-medium text-slate-300">
                Flag state
              </label>
              <select
                id={stateSelectId}
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100"
              >
                <option value="ALL">Any state</option>
                <option value="ENABLED">Enabled</option>
                <option value="DISABLED">Disabled</option>
              </select>
            </div>

            {/* Environment Selector Pills */}
            <div className="md:col-span-3 space-y-1.5">
              <span className="block text-xs font-medium text-slate-300">Environment scope</span>
              <div className="inline-flex w-full rounded-lg bg-[#080B12] border border-slate-700/80 p-1 gap-1" role="group" aria-label="Environment scope selector">
                {[
                  { id: 'ALL', label: 'All' },
                  { id: 'development', label: 'Dev' },
                  { id: 'staging', label: 'Stg' },
                  { id: 'production', label: 'Prod' },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    aria-pressed={envFocus === opt.id}
                    onClick={() => setEnvFocus(opt.id)}
                    className={`flex-1 py-1 rounded text-xs font-medium transition-colors ${
                      envFocus === opt.id
                        ? 'bg-indigo-600 text-white'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
          </form>
        </search>

        <div className="flex items-center justify-between text-xs text-slate-400 pt-1 border-t border-slate-800/70">
          <span className="inline-flex items-center gap-1.5">
            <Filter className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
            <span>
              Showing <strong className="text-slate-200 tabular-nums">{filteredFlags.length}</strong> of{' '}
              <strong className="text-slate-200 tabular-nums">{comparisons.length}</strong> flags
            </span>
          </span>
          {(searchQuery || statusFilter !== 'ALL' || envFocus !== 'ALL' || stateFilter !== 'ALL') && (
            <button
              type="button"
              onClick={() => {
                setSearchQuery('');
                setStatusFilter('ALL');
                setEnvFocus('ALL');
                setStateFilter('ALL');
              }}
              className="text-indigo-400 hover:text-indigo-300 font-medium"
            >
              Reset filters
            </button>
          )}
        </div>
      </div>

      {/* Matrix Table */}
      {filteredFlags.length === 0 ? (
        <EmptyState
          icon={Layers}
          title={
            comparisons.length === 0
              ? 'No feature flags available yet'
              : 'No flags match your current filters'
          }
          description={
            comparisons.length === 0
              ? 'Start Flagsmith via Docker Compose and configure environment keys in backend/.env to inspect real flag parity.'
              : 'Adjust your search query, status filter, or environment scope.'
          }
          actionLabel={comparisons.length === 0 ? 'Go to Settings' : 'Clear Filters'}
          onAction={
            comparisons.length === 0
              ? () => onNavigate('settings')
              : () => {
                  setSearchQuery('');
                  setStatusFilter('ALL');
                  setEnvFocus('ALL');
                  setStateFilter('ALL');
                }
          }
        />
      ) : (
        <div
          tabIndex={0}
          role="region"
          aria-labelledby={captionId}
          className="table-wrapper rounded-xl bg-[#0D121D] border border-slate-800/90"
        >
          <table className="responsive-matrix-table text-left text-sm">
            <caption id={captionId} className="visually-hidden">
              Feature flags comparison across Development, Staging, and Production environments
            </caption>
            <thead className="border-b border-slate-800 text-xs font-semibold uppercase tracking-wider text-slate-400">
              <tr>
                <th scope="col" className="px-5 py-3.5">Feature Flag</th>
                {showDev && <th scope="col" className="px-5 py-3.5">Development</th>}
                {showStaging && <th scope="col" className="px-5 py-3.5">Staging</th>}
                {showProd && <th scope="col" className="px-5 py-3.5">Production</th>}
                <th scope="col" className="px-5 py-3.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filteredFlags.map((flag) => {
                const devState = getEnvState(flag, 'development');
                const stgState = getEnvState(flag, 'staging');
                const prdState = getEnvState(flag, 'production');

                return (
                  <tr key={flag.flag_name} className="hover:bg-slate-800/25 transition-colors">
                    <th scope="row" className="px-5 py-4 font-normal align-top">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <GitBranch className="w-3.5 h-3.5 text-indigo-400 shrink-0" aria-hidden="true" />
                          <code className="font-mono text-sm font-medium text-slate-100">
                            {flag.flag_name}
                          </code>
                          {flag.feature_type && (
                            <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-800/90 text-slate-400 border border-slate-700/70">
                              {flag.feature_type}
                            </span>
                          )}
                          {flag.is_server_key_only && (
                            <span className="inline-flex items-center gap-1 text-[10px] font-medium px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/25">
                              <ShieldAlert className="w-3 h-3" aria-hidden="true" />
                              <span>Server-only</span>
                            </span>
                          )}
                        </div>
                        {flag.description && (
                          <p className="text-xs text-slate-400 pl-5.5">{flag.description}</p>
                        )}
                      </div>
                    </th>

                    {showDev && (
                      <td data-label="Development" className="px-5 py-4 align-top">
                        <FlagStatePill state={devState} />
                      </td>
                    )}
                    {showStaging && (
                      <td data-label="Staging" className="px-5 py-4 align-top">
                        <FlagStatePill state={stgState} />
                      </td>
                    )}
                    {showProd && (
                      <td data-label="Production" className="px-5 py-4 align-top">
                        <FlagStatePill state={prdState} />
                      </td>
                    )}

                    <td data-label="Status" className="px-5 py-4 align-top">
                      <div className="flex flex-col items-end sm:items-start gap-2">
                        <div className="flex items-center gap-2 flex-wrap">
                          <StatusBadge status={flag.drift_status} />
                          <button
                            type="button"
                            onClick={() =>
                              onStagePromotion({
                                flag_name: flag.flag_name,
                                source_env: 'staging',
                                target_env: 'production',
                                proposed_enabled: stgState.enabled ?? true,
                                proposed_value: stgState.value || '',
                                reason: flag.recommendation || 'Promote verified flag state to Production',
                              })
                            }
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-[#121826] hover:bg-slate-800 border border-slate-700/80 text-xs font-medium text-slate-200 transition-colors"
                          >
                            <span>Promote</span>
                            <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                        </div>
                        <p className="text-xs text-slate-400 max-w-xs text-right sm:text-left">
                          {flag.drift_reasons?.[0] || flag.recommendation}
                        </p>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
