import React, { useId, useMemo, useState } from 'react';
import { ArrowLeftRight, ArrowRight, GitCompareArrows, ShieldCheck } from 'lucide-react';
import { FlagStatePill } from '../ui/StatusBadge';
import { EmptyState, FlagsmithOfflineBanner, LoadingPanel } from '../ui/StateBanner';
import { computeEnvironmentDiff, ENVIRONMENT_LABELS, ENVIRONMENT_ORDER } from '../../utils/flagUtils';

const DIFF_BADGES = {
  STATE_CHANGED: {
    label: 'Toggle Diff',
    classes: 'bg-amber-500/10 text-amber-300 border-amber-500/25',
  },
  VALUE_CHANGED: {
    label: 'Value Diff',
    classes: 'bg-blue-500/10 text-blue-300 border-blue-500/25',
  },
  MISSING_IN_TARGET: {
    label: 'Missing in Target',
    classes: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
  },
  ONLY_IN_TARGET: {
    label: 'Target Only',
    classes: 'bg-purple-500/10 text-purple-300 border-purple-500/25',
  },
  IN_SYNC: {
    label: 'Identical',
    classes: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25',
  },
  UNCONFIGURED: {
    label: 'Unconfigured',
    classes: 'bg-slate-800 text-slate-400 border-slate-700',
  },
};

export default function ConfigurationDiffView({
  loading,
  comparison,
  onNavigate,
  onStagePromotion,
}) {
  const [sourceEnv, setSourceEnv] = useState('staging');
  const [targetEnv, setTargetEnv] = useState('production');
  const [onlyDifferences, setOnlyDifferences] = useState(true);

  const sourceSelectId = useId();
  const targetSelectId = useId();
  const diffOnlyCheckboxId = useId();

  const comparisons = useMemo(() => comparison?.comparisons || [], [comparison]);

  const diffItems = useMemo(
    () => computeEnvironmentDiff(comparisons, sourceEnv, targetEnv),
    [comparisons, sourceEnv, targetEnv]
  );

  const visibleItems = useMemo(
    () => (onlyDifferences ? diffItems.filter((item) => item.hasDiff) : diffItems),
    [diffItems, onlyDifferences]
  );

  const diffCount = diffItems.filter((item) => item.hasDiff).length;

  if (loading && !comparison) {
    return <LoadingPanel label="Computing environment configuration diff..." />;
  }

  return (
    <div className="space-y-5">
      <FlagsmithOfflineBanner
        healthInfo={comparison?.flagsmith_health}
        overallSafety={comparison?.overall_safety}
        onOpenSettings={() => onNavigate('settings')}
      />

      {/* Environment Pair Selector */}
      <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto_1fr] gap-3 items-end flex-1 max-w-2xl">
          <div className="space-y-1.5">
            <label htmlFor={sourceSelectId} className="block text-xs font-medium text-slate-300">
              Source environment (baseline)
            </label>
            <select
              id={sourceSelectId}
              value={sourceEnv}
              onChange={(e) => setSourceEnv(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100"
            >
              {ENVIRONMENT_ORDER.map((envId) => (
                <option key={envId} value={envId}>
                  {ENVIRONMENT_LABELS[envId]}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            onClick={() => {
              setSourceEnv(targetEnv);
              setTargetEnv(sourceEnv);
            }}
            aria-label="Swap source and target environments"
            className="p-2.5 rounded-lg bg-[#121826] hover:bg-slate-800 border border-slate-700/80 text-slate-300 transition-colors self-end justify-self-center"
          >
            <ArrowLeftRight className="w-4 h-4" aria-hidden="true" />
          </button>

          <div className="space-y-1.5">
            <label htmlFor={targetSelectId} className="block text-xs font-medium text-slate-300">
              Target environment (compare against)
            </label>
            <select
              id={targetSelectId}
              value={targetEnv}
              onChange={(e) => setTargetEnv(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100"
            >
              {ENVIRONMENT_ORDER.map((envId) => (
                <option key={envId} value={envId}>
                  {ENVIRONMENT_LABELS[envId]}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex items-center justify-between lg:justify-end gap-4">
          <div className="flex items-center gap-2">
            <input
              id={diffOnlyCheckboxId}
              type="checkbox"
              checked={onlyDifferences}
              onChange={(e) => setOnlyDifferences(e.target.checked)}
              className="w-4 h-4 rounded"
            />
            <label htmlFor={diffOnlyCheckboxId} className="text-xs font-medium text-slate-300 cursor-pointer">
              Differences only ({diffCount})
            </label>
          </div>
        </div>
      </div>

      {/* Same environment warning */}
      {sourceEnv === targetEnv && (
        <div className="rounded-xl bg-blue-950/25 border border-blue-500/30 p-3.5 text-xs text-blue-200">
          Source and target are both set to <strong>{ENVIRONMENT_LABELS[sourceEnv]}</strong>. Select two different environments to inspect configuration drift.
        </div>
      )}

      {/* Diff List */}
      {comparisons.length === 0 ? (
        <EmptyState
          icon={GitCompareArrows}
          title="No Flagsmith flags available to diff"
          description="Connect your self-hosted Flagsmith instance in Settings to compare environment configurations."
          actionLabel="Go to Settings"
          onAction={() => onNavigate('settings')}
        />
      ) : visibleItems.length === 0 ? (
        <EmptyState
          icon={ShieldCheck}
          title={`No differences between ${ENVIRONMENT_LABELS[sourceEnv]} and ${ENVIRONMENT_LABELS[targetEnv]}`}
          description="All discovered feature flags and remote configuration values match identically across these two environments."
          actionLabel="Show All Flags"
          onAction={() => setOnlyDifferences(false)}
        />
      ) : (
        <div className="space-y-3">
          {visibleItems.map((item) => {
            const badge = DIFF_BADGES[item.diffType] || DIFF_BADGES.IN_SYNC;
            const canPromote =
              sourceEnv !== targetEnv && item.source.present && item.hasDiff;

            return (
              <article
                key={item.flag_name}
                className={`rounded-xl bg-[#0D121D] border p-5 space-y-4 ${
                  item.hasDiff ? 'border-slate-700/80' : 'border-slate-800/80 opacity-85'
                }`}
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2.5 flex-wrap">
                      <code className="font-mono text-sm font-semibold text-slate-100">
                        {item.flag_name}
                      </code>
                      <span
                        className={`inline-flex items-center px-2 py-0.5 rounded border text-xs font-medium ${badge.classes}`}
                      >
                        {badge.label}
                      </span>
                    </div>
                    {item.diffReasons.length > 0 && (
                      <p className="text-xs text-slate-400">{item.diffReasons.join(' · ')}</p>
                    )}
                  </div>

                  {canPromote && (
                    <button
                      type="button"
                      onClick={() =>
                        onStagePromotion({
                          flag_name: item.flag_name,
                          source_env: sourceEnv,
                          target_env: targetEnv,
                          proposed_enabled: item.source.enabled ?? true,
                          proposed_value: item.source.value || '',
                          reason: `Sync ${item.flag_name} from ${ENVIRONMENT_LABELS[sourceEnv]} to ${ENVIRONMENT_LABELS[targetEnv]}`,
                        })
                      }
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white transition-colors shrink-0 self-start sm:self-center"
                    >
                      <span>Promote to {ENVIRONMENT_LABELS[targetEnv]}</span>
                      <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  )}
                </div>

                {/* Side-by-side Diff Grid */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="rounded-lg bg-[#080B12] border border-slate-800/90 p-3.5 space-y-2">
                    <div className="flex items-center justify-between text-[11px] uppercase tracking-wider font-semibold text-slate-400">
                      <span>Source · {ENVIRONMENT_LABELS[sourceEnv]}</span>
                      <span className="font-mono text-indigo-400">baseline</span>
                    </div>
                    <FlagStatePill state={item.source} />
                  </div>

                  <div
                    className={`rounded-lg bg-[#080B12] border p-3.5 space-y-2 ${
                      item.hasDiff ? 'border-amber-500/30' : 'border-slate-800/90'
                    }`}
                  >
                    <div className="flex items-center justify-between text-[11px] uppercase tracking-wider font-semibold text-slate-400">
                      <span>Target · {ENVIRONMENT_LABELS[targetEnv]}</span>
                      <span className="font-mono text-slate-500">current</span>
                    </div>
                    <FlagStatePill state={item.target} />
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
