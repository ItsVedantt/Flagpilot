import React, { useCallback, useEffect, useId, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  Cpu,
  History,
  Lock,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { StatusBadge } from '../ui/StatusBadge';
import { ErrorBanner, LoadingPanel } from '../ui/StateBanner';
import api from '../../services/api';
import { ENVIRONMENT_LABELS, formatDateTime } from '../../utils/flagUtils';

const ENV_OPTIONS = [
  { value: 'development', label: 'Development' },
  { value: 'staging', label: 'Staging' },
  { value: 'production', label: 'Production' },
];

export default function AdvisorView({
  comparison,
  advisorStatus,
  onNavigate,
  onStagePromotion,
}) {
  const [selectedFlag, setSelectedFlag] = useState('');
  const [simulateProposal, setSimulateProposal] = useState(false);
  const [sourceEnv, setSourceEnv] = useState('staging');
  const [targetEnv, setTargetEnv] = useState('production');
  const [proposedEnabled, setProposedEnabled] = useState(true);
  const [proposedValue, setProposedValue] = useState('');
  const [preferFallback, setPreferFallback] = useState(false);

  const [analyzing, setAnalyzing] = useState(true);
  const [error, setError] = useState(null);
  const [report, setReport] = useState(null);
  const [checkedChecklist, setCheckedChecklist] = useState({});
  const [showBaselineDetails, setShowBaselineDetails] = useState(false);

  const flagSelectId = useId();
  const simulateToggleId = useId();
  const sourceEnvId = useId();
  const targetEnvId = useId();
  const proposedStateId = useId();
  const proposedValueId = useId();
  const fallbackToggleId = useId();

  const availableFlags = useMemo(
    () => (comparison?.comparisons || []).map((c) => c.flag_name),
    [comparison]
  );

  const buildRequestPayload = useCallback(() => {
    const payload = {
      prefer_fallback: preferFallback,
    };
    if (selectedFlag) {
      payload.flag_name = selectedFlag;
    }
    if (selectedFlag && simulateProposal) {
      payload.source_env = sourceEnv;
      payload.target_env = targetEnv;
      payload.proposed_enabled = proposedEnabled;
      payload.proposed_value = proposedValue.trim() ? proposedValue.trim() : null;
    }
    return payload;
  }, [
    preferFallback,
    proposedEnabled,
    proposedValue,
    selectedFlag,
    simulateProposal,
    sourceEnv,
    targetEnv,
  ]);

  useEffect(() => {
    let active = true;
    async function loadInitialAnalysis() {
      try {
        const res = await api.analyzeReleaseAdvice({ prefer_fallback: false });
        if (!active) return;
        setReport(res);
        setError(null);
        setCheckedChecklist({});
      } catch (err) {
        if (!active) return;
        setError(
          err?.response?.data?.detail ||
            err?.message ||
            'Failed to retrieve advisory analysis from backend.'
        );
      } finally {
        if (active) setAnalyzing(false);
      }
    }
    loadInitialAnalysis();
    return () => {
      active = false;
    };
  }, []);

  const handleRunAnalysis = async (e) => {
    e?.preventDefault();
    setAnalyzing(true);
    setError(null);
    try {
      const res = await api.analyzeReleaseAdvice(buildRequestPayload());
      setReport(res);
      setCheckedChecklist({});
    } catch (err) {
      setError(
        err?.response?.data?.detail ||
          err?.message ||
          'Failed to retrieve advisory analysis from backend.'
      );
    } finally {
      setAnalyzing(false);
    }
  };

  const handleToggleChecklistItem = (index) => {
    setCheckedChecklist((prev) => ({
      ...prev,
      [index]: !prev[index],
    }));
  };

  const handleStageToReleaseCenter = () => {
    if (!selectedFlag || !onStagePromotion) return;
    onStagePromotion({
      flag_name: selectedFlag,
      source_env: sourceEnv,
      target_env: targetEnv,
      proposed_enabled: simulateProposal ? proposedEnabled : true,
      proposed_value: simulateProposal && proposedValue.trim() ? proposedValue.trim() : '',
      reason: `Staged from Release Advisor review (${report?.mode === 'llm' ? 'AI + deterministic baseline' : 'deterministic rule advisor'}).`,
    });
  };

  const analysis = report?.analysis;
  const baseline = report?.deterministic_baseline;
  const availability = report?.data_availability;
  const activeModeLabel =
    report?.mode === 'llm'
      ? `LLM Active (${report.provider}${report.model ? ` · ${report.model}` : ''})`
      : 'Rule-Based Fallback';

  const statusProviderLabel = advisorStatus
    ? `${advisorStatus.active_provider} (${advisorStatus.model})`
    : 'Checking provider...';

  return (
    <div className="space-y-6">
      {/* Mandatory Advisory-Only Guardrail Banner */}
      <section
        aria-label="Advisory Safety Notice"
        className="rounded-xl bg-indigo-950/25 border border-indigo-500/30 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
      >
        <div className="flex items-start gap-3">
          <Lock className="w-5 h-5 text-indigo-400 shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-1 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-indigo-100">
                Advisory Only — Zero Direct Mutation
              </h2>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-500/15 border border-indigo-400/30 text-[11px] font-medium text-indigo-200">
                <ShieldCheck className="w-3 h-3" aria-hidden="true" />
                <span>Cannot modify flags or bypass approvals</span>
              </span>
            </div>
            <p className="text-slate-300 leading-relaxed">
              Every summary is grounded strictly in retrieved Flagsmith telemetry, deterministic safety
              rules, and SQLite audit history. Human review in Release Center remains mandatory for all
              flag changes.
            </p>
          </div>
        </div>
        <div className="text-xs text-right shrink-0 space-y-1">
          <span className="block text-slate-400">Configured Backend Provider</span>
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#080B12] border border-slate-800 font-mono text-slate-200">
            <Cpu className="w-3.5 h-3.5 text-indigo-400" aria-hidden="true" />
            <span>{statusProviderLabel}</span>
          </span>
        </div>
      </section>

      {/* Analysis Parameters Form */}
      <section className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-indigo-400" aria-hidden="true" />
              <span>Analyze Release Posture</span>
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Analyze all environments or focus on a specific flag and simulated target release.
            </p>
          </div>

          {report && (
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs font-medium self-start ${
                report.mode === 'llm'
                  ? 'bg-indigo-500/12 border-indigo-500/30 text-indigo-200'
                  : 'bg-slate-800/90 border-slate-700 text-slate-200'
              }`}
            >
              <Bot className="w-3.5 h-3.5 text-indigo-400" aria-hidden="true" />
              <span>{activeModeLabel}</span>
            </span>
          )}
        </div>

        <form onSubmit={handleRunAnalysis} className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 items-end">
            <div className="space-y-1.5">
              <label htmlFor={flagSelectId} className="block text-xs font-medium text-slate-300">
                Focus Feature Flag (Optional)
              </label>
              <select
                id={flagSelectId}
                value={selectedFlag}
                onChange={(e) => {
                  const nextFlag = e.target.value;
                  setSelectedFlag(nextFlag);
                  if (!nextFlag) setSimulateProposal(false);
                }}
                className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100 focus:outline-none focus:border-indigo-500"
              >
                <option value="">All flags (workspace overview)</option>
                {availableFlags.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-2.5 py-2">
              <input
                id={simulateToggleId}
                type="checkbox"
                checked={simulateProposal}
                disabled={!selectedFlag}
                onChange={(e) => setSimulateProposal(e.target.checked)}
                className="w-4 h-4 rounded border-slate-700 bg-[#080B12] text-indigo-500 focus:ring-indigo-500 disabled:opacity-40"
              />
              <label
                htmlFor={simulateToggleId}
                className={`text-xs font-medium ${
                  selectedFlag ? 'text-slate-200' : 'text-slate-500'
                }`}
              >
                Simulate proposed release target
              </label>
            </div>

            <div className="flex items-center gap-2.5 py-2">
              <input
                id={fallbackToggleId}
                type="checkbox"
                checked={preferFallback}
                onChange={(e) => setPreferFallback(e.target.checked)}
                className="w-4 h-4 rounded border-slate-700 bg-[#080B12] text-indigo-500 focus:ring-indigo-500"
              />
              <label htmlFor={fallbackToggleId} className="text-xs font-medium text-slate-300">
                Use deterministic rule-based advisor only
              </label>
            </div>
          </div>

          {selectedFlag && simulateProposal && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 p-3.5 rounded-lg bg-[#080B12] border border-slate-800/90">
              <div className="space-y-1.5">
                <label htmlFor={sourceEnvId} className="block text-xs font-medium text-slate-400">
                  Source Environment
                </label>
                <select
                  id={sourceEnvId}
                  value={sourceEnv}
                  onChange={(e) => setSourceEnv(e.target.value)}
                  className="w-full px-3 py-1.5 rounded-lg bg-[#0D121D] border border-slate-700/80 text-xs text-slate-100"
                >
                  {ENV_OPTIONS.map((env) => (
                    <option key={env.value} value={env.value}>
                      {env.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor={targetEnvId} className="block text-xs font-medium text-slate-400">
                  Target Environment
                </label>
                <select
                  id={targetEnvId}
                  value={targetEnv}
                  onChange={(e) => setTargetEnv(e.target.value)}
                  className="w-full px-3 py-1.5 rounded-lg bg-[#0D121D] border border-slate-700/80 text-xs text-slate-100"
                >
                  {ENV_OPTIONS.map((env) => (
                    <option key={env.value} value={env.value}>
                      {env.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor={proposedStateId} className="block text-xs font-medium text-slate-400">
                  Proposed State
                </label>
                <select
                  id={proposedStateId}
                  value={proposedEnabled ? 'true' : 'false'}
                  onChange={(e) => setProposedEnabled(e.target.value === 'true')}
                  className="w-full px-3 py-1.5 rounded-lg bg-[#0D121D] border border-slate-700/80 text-xs text-slate-100"
                >
                  <option value="true">Enabled (ON)</option>
                  <option value="false">Disabled (OFF)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor={proposedValueId} className="block text-xs font-medium text-slate-400">
                  Proposed Config Value (Optional)
                </label>
                <input
                  id={proposedValueId}
                  type="text"
                  value={proposedValue}
                  onChange={(e) => setProposedValue(e.target.value)}
                  placeholder="Leave blank to keep/unset"
                  className="w-full px-3 py-1.5 rounded-lg bg-[#0D121D] border border-slate-700/80 text-xs text-slate-100 placeholder:text-slate-600"
                />
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="submit"
              disabled={analyzing}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${analyzing ? 'animate-spin' : ''}`} aria-hidden="true" />
              <span>{analyzing ? 'Analyzing Retrieved Telemetry...' : 'Run Release Analysis'}</span>
            </button>

            {selectedFlag && onStagePromotion && (
              <button
                type="button"
                onClick={handleStageToReleaseCenter}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#121826] hover:bg-slate-800 border border-slate-700/80 text-xs font-medium text-slate-200 transition-colors"
              >
                <span>Stage &ldquo;{selectedFlag}&rdquo; in Release Center</span>
                <ArrowRight className="w-3.5 h-3.5 text-indigo-400" aria-hidden="true" />
              </button>
            )}
          </div>
        </form>
      </section>

      {error && (
        <ErrorBanner title="Release Advisor Unavailable" message={error} onRetry={handleRunAnalysis} />
      )}

      {analyzing && !report && <LoadingPanel label="Analyzing real Flagsmith snapshot and audit history..." />}

      {report && (
        <>
          {/* Fallback / Telemetry Completeness Notices */}
          {report.fallback_reason && (
            <div
              role="status"
              className="rounded-xl bg-amber-950/20 border border-amber-500/30 p-3.5 flex items-start gap-3 text-xs"
            >
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
              <div className="space-y-0.5">
                <p className="font-medium text-amber-200">Rule-Based Fallback Active</p>
                <p className="text-amber-200/80">{report.fallback_reason}</p>
              </div>
            </div>
          )}

          {availability && (!availability.flagsmith_reachable || !availability.fetch_complete) && (
            <div
              role="status"
              className="rounded-xl bg-rose-950/20 border border-rose-500/30 p-3.5 flex items-start justify-between gap-3 text-xs"
            >
              <div className="flex items-start gap-3">
                <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
                <div>
                  <p className="font-medium text-rose-200">Incomplete Flagsmith Data</p>
                  <p className="text-rose-200/80 mt-0.5">
                    Incomplete environments:{' '}
                    {availability.incomplete_environments?.length
                      ? availability.incomplete_environments.map((e) => ENVIRONMENT_LABELS[e] || e).join(', ')
                      : 'All environments unreachable'}
                    . Missing telemetry is never classified as safe.
                  </p>
                </div>
              </div>
              {onNavigate && (
                <button
                  type="button"
                  onClick={() => onNavigate('settings')}
                  className="px-2.5 py-1 rounded-md bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/30 text-rose-200 font-medium shrink-0"
                >
                  Open Settings
                </button>
              )}
            </div>
          )}

          {/* Grounded Telemetry Metadata Strip */}
          {availability && (
            <section className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 px-4 py-3">
                <span className="block text-[11px] uppercase tracking-wider text-slate-400">Flags Analyzed</span>
                <span className="mt-1 block text-lg font-semibold text-slate-100 tabular-nums">
                  {availability.total_flags}
                </span>
              </div>
              <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 px-4 py-3">
                <span className="block text-[11px] uppercase tracking-wider text-slate-400">Env Differences</span>
                <span className="mt-1 block text-lg font-semibold text-amber-300 tabular-nums">
                  {availability.flags_with_differences}
                </span>
              </div>
              <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 px-4 py-3">
                <span className="block text-[11px] uppercase tracking-wider text-slate-400">Audit Events Read</span>
                <span className="mt-1 block text-lg font-semibold text-slate-100 tabular-nums">
                  {availability.audit_events_count}
                </span>
              </div>
              <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 px-4 py-3">
                <span className="block text-[11px] uppercase tracking-wider text-slate-400">Generated At</span>
                <span className="mt-1 block text-xs font-mono text-slate-200 truncate">
                  {formatDateTime(report.generated_at)}
                </span>
              </div>
            </section>
          )}

          {/* Core Advisory Cards */}
          {analysis && (
            <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* 1. Environment Differences in Plain English */}
              <article className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-100">
                    Environment Differences Summary
                  </h3>
                  {onNavigate && (
                    <button
                      type="button"
                      onClick={() => onNavigate('diff')}
                      className="text-xs text-indigo-300 hover:text-indigo-200 inline-flex items-center gap-1"
                    >
                      <span>Open Diff</span>
                      <ArrowRight className="w-3 h-3" aria-hidden="true" />
                    </button>
                  )}
                </div>
                <p className="text-xs text-slate-300 leading-relaxed whitespace-pre-line">
                  {analysis.environment_differences_summary}
                </p>
                {analysis.referenced_flags?.length > 0 && (
                  <div className="pt-1 flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] text-slate-500 mr-1">Referenced flags:</span>
                    {analysis.referenced_flags.map((flag) => (
                      <span
                        key={flag}
                        className="px-2 py-0.5 rounded bg-[#080B12] border border-slate-800 font-mono text-[11px] text-indigo-300"
                      >
                        {flag}
                      </span>
                    ))}
                  </div>
                )}
              </article>

              {/* 2. Risk Rating Rationale */}
              <article className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-100">Risk Rating Explanation</h3>
                  {baseline && <StatusBadge status={baseline.overall_risk} />}
                </div>
                <p className="text-xs text-slate-300 leading-relaxed whitespace-pre-line">
                  {analysis.risk_rating_explanation}
                </p>
              </article>

              {/* 3. Pre-Release Checklist */}
              <article className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                    <CheckSquare className="w-4 h-4 text-indigo-400" aria-hidden="true" />
                    <span>Pre-Release Verification Checklist</span>
                  </h3>
                  <span className="text-[11px] text-slate-400 tabular-nums">
                    {Object.values(checkedChecklist).filter(Boolean).length} /{' '}
                    {analysis.release_checklist.length} checked
                  </span>
                </div>
                <ul className="space-y-2">
                  {analysis.release_checklist.map((step, idx) => {
                    const checked = Boolean(checkedChecklist[idx]);
                    const itemId = `checklist-step-${idx}`;
                    return (
                      <li
                        key={step}
                        className={`flex items-start gap-2.5 p-2.5 rounded-lg border text-xs transition-colors ${
                          checked
                            ? 'bg-emerald-950/20 border-emerald-500/25 text-slate-400 line-through'
                            : 'bg-[#080B12] border-slate-800/80 text-slate-200'
                        }`}
                      >
                        <input
                          id={itemId}
                          type="checkbox"
                          checked={checked}
                          onChange={() => handleToggleChecklistItem(idx)}
                          className="mt-0.5 w-3.5 h-3.5 rounded border-slate-600 bg-[#0D121D] text-indigo-500"
                        />
                        <label htmlFor={itemId} className="cursor-pointer leading-relaxed">
                          {step}
                        </label>
                      </li>
                    );
                  })}
                </ul>
              </article>

              {/* 4. Suggested Next Actions & 5. Audit Summary */}
              <div className="space-y-4">
                <article className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-slate-100">Suggested Next Actions</h3>
                    {onNavigate && (
                      <button
                        type="button"
                        onClick={() => onNavigate('release')}
                        className="text-xs text-indigo-300 hover:text-indigo-200 inline-flex items-center gap-1"
                      >
                        <span>Release Center</span>
                        <ArrowRight className="w-3 h-3" aria-hidden="true" />
                      </button>
                    )}
                  </div>
                  <ul className="space-y-2">
                    {analysis.suggested_next_actions.map((action) => (
                      <li
                        key={action}
                        className="flex items-start gap-2 p-2.5 rounded-lg bg-[#080B12] border border-slate-800/80 text-xs text-slate-200 leading-relaxed"
                      >
                        <ArrowRight
                          className="w-3.5 h-3.5 text-indigo-400 shrink-0 mt-0.5"
                          aria-hidden="true"
                        />
                        <span>{action}</span>
                      </li>
                    ))}
                  </ul>
                </article>

                <article className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                      <History className="w-4 h-4 text-blue-400" aria-hidden="true" />
                      <span>Audit & Approval Summary</span>
                    </h3>
                    {onNavigate && (
                      <button
                        type="button"
                        onClick={() => onNavigate('audit')}
                        className="text-xs text-indigo-300 hover:text-indigo-200 inline-flex items-center gap-1"
                      >
                        <span>View Logs</span>
                        <ArrowRight className="w-3 h-3" aria-hidden="true" />
                      </button>
                    )}
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed whitespace-pre-line">
                    {analysis.audit_summary}
                  </p>
                </article>
              </div>
            </section>
          )}

          {/* Always-Available Deterministic Non-AI Baseline */}
          {baseline && (
            <section className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2.5">
                  <ShieldCheck className="w-4 h-4 text-blue-400" aria-hidden="true" />
                  <h3 className="text-sm font-semibold text-slate-100">
                    Deterministic Safety Baseline (Non-AI Authoritative Reference)
                  </h3>
                  <StatusBadge status={baseline.overall_risk} />
                  <span
                    className={`px-2 py-0.5 rounded border text-[11px] font-medium ${
                      baseline.safe_to_release
                        ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
                        : 'bg-rose-500/10 border-rose-500/25 text-rose-300'
                    }`}
                  >
                    {baseline.safe_to_release ? 'Safe to Release: Yes' : 'Safe to Release: No'}
                  </span>
                </div>

                <button
                  type="button"
                  onClick={() => setShowBaselineDetails((prev) => !prev)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#121826] hover:bg-slate-800 border border-slate-700/80 text-xs font-medium text-slate-300 self-start"
                >
                  <span>{showBaselineDetails ? 'Hide Rule Details' : 'Inspect Rule-Based Output'}</span>
                  {showBaselineDetails ? (
                    <ChevronUp className="w-3.5 h-3.5" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                </button>
              </div>

              <p className="text-xs text-slate-300 leading-relaxed">
                {baseline.plain_english_explanation}
              </p>

              <div className="flex flex-wrap gap-2 text-[11px]">
                {['HIGH', 'MEDIUM', 'LOW', 'UNKNOWN'].map((level) => (
                  <span
                    key={level}
                    className="px-2 py-0.5 rounded bg-[#080B12] border border-slate-800 text-slate-300 tabular-nums"
                  >
                    {level}: {baseline.risk_counts?.[level] ?? 0}
                  </span>
                ))}
              </div>

              {showBaselineDetails && baseline.rule_based_advice && (
                <div className="mt-3 p-4 rounded-lg bg-[#080B12] border border-slate-800 space-y-3 text-xs text-slate-300">
                  <div>
                    <p className="font-semibold text-slate-200">Deterministic Diff Summary</p>
                    <p className="mt-1 text-slate-400 leading-relaxed">
                      {baseline.rule_based_advice.environment_differences_summary}
                    </p>
                  </div>
                  <div>
                    <p className="font-semibold text-slate-200">Deterministic Risk Explanation</p>
                    <p className="mt-1 text-slate-400 leading-relaxed">
                      {baseline.rule_based_advice.risk_rating_explanation}
                    </p>
                  </div>
                  <div>
                    <p className="font-semibold text-slate-200">Deterministic Audit Summary</p>
                    <p className="mt-1 text-slate-400 leading-relaxed">
                      {baseline.rule_based_advice.audit_summary}
                    </p>
                  </div>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
