import React, { useId, useMemo, useState } from 'react';
import {
  Lock,
  Send,
  ArrowRight,
  CheckCircle2,
  XCircle,
  ShieldAlert,
  Eye,
  RotateCcw,
  OctagonAlert,
} from 'lucide-react';
import ConfirmDialog from '../ui/ConfirmDialog';
import { FlagStatePill, StatusBadge } from '../ui/StatusBadge';
import { EmptyState } from '../ui/StateBanner';
import api from '../../services/api';
import {
  assessReleaseRisk,
  ENVIRONMENT_LABELS,
  formatDateTime,
  getEnvState,
} from '../../utils/flagUtils';

export default function ReleaseCenterView({
  comparison,
  approvals = [],
  draftRequest,
  onClearDraft,
  onCreateApproval,
  onActionApproval,
  onRollbackApproval,
}) {
  const [formState, setFormState] = useState(() => ({
    flag_name: draftRequest?.flag_name || '',
    source_env: draftRequest?.source_env || 'staging',
    target_env: draftRequest?.target_env || 'production',
    proposed_enabled: draftRequest?.proposed_enabled ?? true,
    proposed_value: draftRequest?.proposed_value || '',
    requester: 'Developer',
    reason: draftRequest?.reason || '',
  }));

  const [statusFilter, setStatusFilter] = useState('ALL');
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [backendAssessment, setBackendAssessment] = useState(null);
  const [assessingBackend, setAssessingBackend] = useState(false);

  // Review modal state
  const [reviewDialog, setReviewDialog] = useState(null); // { request, action }
  const [reviewerName, setReviewerName] = useState('Release Manager');
  const [reviewNotes, setReviewNotes] = useState('');
  const [confirmProduction, setConfirmProduction] = useState(false);
  const [reviewDialogError, setReviewDialogError] = useState(null);
  const [reviewSubmitting, setReviewSubmitting] = useState(false);

  // Rollback modal state
  const [rollbackDialog, setRollbackDialog] = useState(null); // request
  const [rollbackActor, setRollbackActor] = useState('Release Manager');
  const [rollbackNotes, setRollbackNotes] = useState('');
  const [confirmRollback, setConfirmRollback] = useState(false);
  const [confirmRollbackProd, setConfirmRollbackProd] = useState(false);
  const [rollbackDialogError, setRollbackDialogError] = useState(null);
  const [rollbackSubmitting, setRollbackSubmitting] = useState(false);

  const formHeadingId = useId();
  const flagListId = useId();
  const flagInputId = useId();
  const sourceEnvId = useId();
  const targetEnvId = useId();
  const valueInputId = useId();
  const requesterId = useId();
  const reasonId = useId();
  const reviewerInputId = useId();
  const notesInputId = useId();
  const prodConfirmId = useId();
  const rbActorId = useId();
  const rbNotesId = useId();
  const rbConfirmId = useId();
  const rbProdConfirmId = useId();

  const comparisons = useMemo(() => comparison?.comparisons || [], [comparison]);
  const flagsmithReachable = comparison?.flagsmith_health?.reachable ?? false;
  const fetchComplete = comparison?.overall_safety?.fetch_complete ?? false;

  const liveRisk = useMemo(
    () =>
      assessReleaseRisk({
        flagName: formState.flag_name.trim(),
        sourceEnv: formState.source_env,
        targetEnv: formState.target_env,
        proposedEnabled: formState.proposed_enabled,
        proposedValue: formState.proposed_value,
        comparisons,
        flagsmithReachable,
        fetchComplete,
      }),
    [formState, comparisons, flagsmithReachable, fetchComplete]
  );

  const currentTargetState = liveRisk.liveFlag
    ? getEnvState(liveRisk.liveFlag, formState.target_env)
    : null;

  const filteredApprovals = useMemo(() => {
    if (statusFilter === 'ALL') return approvals;
    return approvals.filter((req) => req.status === statusFilter);
  }, [approvals, statusFilter]);

  const handleRunBackendAssessment = async () => {
    if (!formState.flag_name.trim()) return;
    setAssessingBackend(true);
    setFeedback(null);
    try {
      const result = await api.assessRelease({
        flag_name: formState.flag_name.trim(),
        source_env: formState.source_env,
        target_env: formState.target_env,
        proposed_enabled: formState.proposed_enabled,
        proposed_value: formState.proposed_value.trim() || null,
      });
      setBackendAssessment(result);
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err.response?.data?.detail || err.message || 'Could not run backend risk check.',
      });
    } finally {
      setAssessingBackend(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formState.flag_name.trim() || !formState.reason.trim()) return;

    setSubmitting(true);
    setFeedback(null);
    try {
      await onCreateApproval({
        ...formState,
        flag_name: formState.flag_name.trim(),
        proposed_value: formState.proposed_value.trim() || null,
        requester: formState.requester.trim() || 'Developer',
        reason: formState.reason.trim(),
      });
      setFormState({
        flag_name: '',
        source_env: 'staging',
        target_env: 'production',
        proposed_enabled: true,
        proposed_value: '',
        requester: formState.requester,
        reason: '',
      });
      setBackendAssessment(null);
      onClearDraft?.();
      setFeedback({
        type: 'success',
        text: 'Change request created with pre-change snapshot and risk assessment.',
      });
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err.response?.data?.detail || err.message || 'Failed to create change request.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmReview = async () => {
    if (!reviewDialog) return;
    const isProdApprove =
      reviewDialog.action === 'APPROVE' && reviewDialog.request.target_env === 'production';
    if (isProdApprove && !confirmProduction) {
      setReviewDialogError(
        'Production changes require checking the explicit production confirmation box.'
      );
      return;
    }

    setReviewDialogError(null);
    setReviewSubmitting(true);
    setFeedback(null);
    try {
      const updated = await onActionApproval(reviewDialog.request.id, {
        action: reviewDialog.action,
        reviewer: reviewerName.trim() || 'Release Manager',
        notes: reviewNotes.trim() || `${reviewDialog.action} via Release Center`,
        confirm_production: confirmProduction,
      });
      setFeedback({
        type: 'success',
        text:
          updated.status === 'APPLIED'
            ? `Release #${updated.id} executed & verified in Flagsmith (${updated.target_env}).`
            : `Request #${updated.id} updated to ${updated.status}.`,
      });
      setReviewDialog(null);
      setReviewNotes('');
      setConfirmProduction(false);
      setReviewDialogError(null);
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err.response?.data?.detail || err.message || 'Release execution failed.',
      });
      setReviewDialog(null);
    } finally {
      setReviewSubmitting(false);
    }
  };

  const handleConfirmRollback = async () => {
    if (!rollbackDialog) return;
    if (!confirmRollback) {
      setRollbackDialogError('Please confirm rollback before continuing.');
      return;
    }
    if (rollbackDialog.target_env === 'production' && !confirmRollbackProd) {
      setRollbackDialogError('Production rollback requires explicit production confirmation.');
      return;
    }

    setRollbackDialogError(null);
    setRollbackSubmitting(true);
    setFeedback(null);
    try {
      const updated = await onRollbackApproval(rollbackDialog.id, {
        actor: rollbackActor.trim() || 'Release Manager',
        notes: rollbackNotes.trim() || 'Manual rollback from Release Center',
        confirm_rollback: confirmRollback,
        confirm_production: confirmRollbackProd,
      });
      setFeedback({
        type: 'success',
        text: `Release #${updated.id} (${updated.flag_name}) rolled back & verified in Flagsmith.`,
      });
      setRollbackDialog(null);
      setRollbackNotes('');
      setConfirmRollback(false);
      setConfirmRollbackProd(false);
      setRollbackDialogError(null);
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err.response?.data?.detail || err.message || 'Rollback failed.',
      });
      setRollbackDialog(null);
    } finally {
      setRollbackSubmitting(false);
    }
  };

  const activeRiskLevel = backendAssessment?.risk_level || liveRisk.level;

  return (
    <div className="space-y-6">
      {feedback && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-xl border px-4 py-3 text-xs font-medium flex items-center justify-between gap-4 ${
            feedback.type === 'success'
              ? 'bg-emerald-950/30 border-emerald-500/30 text-emerald-200'
              : 'bg-rose-950/30 border-rose-500/30 text-rose-200'
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="text-slate-400 hover:text-white shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Left Column: Stage Change + Risk & Release Preview */}
        <section className="xl:col-span-5 space-y-5">
          <form
            aria-labelledby={formHeadingId}
            onSubmit={handleSubmit}
            className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-4"
          >
            <div className="flex items-center justify-between gap-2 pb-3 border-b border-slate-800/80">
              <div className="flex items-center gap-2">
                <Lock className="w-4 h-4 text-indigo-400" aria-hidden="true" />
                <h2 id={formHeadingId} className="text-sm font-semibold text-slate-100">
                  Create Release Request
                </h2>
              </div>
              {draftRequest && (
                <button
                  type="button"
                  onClick={() => {
                    onClearDraft?.();
                    setBackendAssessment(null);
                    setFormState({
                      flag_name: '',
                      source_env: 'staging',
                      target_env: 'production',
                      proposed_enabled: true,
                      proposed_value: '',
                      requester: formState.requester,
                      reason: '',
                    });
                  }}
                  className="text-[11px] text-slate-400 hover:text-slate-200"
                >
                  Clear staged draft
                </button>
              )}
            </div>

            <div className="space-y-1.5">
              <label htmlFor={flagInputId} className="block text-xs font-medium text-slate-300">
                Feature flag key <span aria-hidden="true" className="text-rose-400">*</span>
              </label>
              <input
                id={flagInputId}
                name="flag_name"
                type="text"
                list={flagListId}
                required
                value={formState.flag_name}
                onChange={(e) => {
                  setBackendAssessment(null);
                  setFormState({ ...formState, flag_name: e.target.value });
                }}
                placeholder="e.g. new_checkout"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm font-mono text-slate-100 placeholder-slate-500"
              />
              <datalist id={flagListId}>
                {comparisons.map((f) => (
                  <option key={f.flag_name} value={f.flag_name} />
                ))}
              </datalist>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <label htmlFor={sourceEnvId} className="block text-xs font-medium text-slate-300">
                  Source environment
                </label>
                <select
                  id={sourceEnvId}
                  name="source_env"
                  value={formState.source_env}
                  onChange={(e) => {
                    setBackendAssessment(null);
                    setFormState({ ...formState, source_env: e.target.value });
                  }}
                  className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100"
                >
                  <option value="development">Development</option>
                  <option value="staging">Staging</option>
                  <option value="production">Production</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label htmlFor={targetEnvId} className="block text-xs font-medium text-slate-300">
                  Target environment
                </label>
                <select
                  id={targetEnvId}
                  name="target_env"
                  value={formState.target_env}
                  onChange={(e) => {
                    setBackendAssessment(null);
                    setFormState({ ...formState, target_env: e.target.value });
                  }}
                  className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100"
                >
                  <option value="staging">Staging</option>
                  <option value="production">Production</option>
                  <option value="development">Development</option>
                </select>
              </div>
            </div>

            <fieldset className="space-y-2">
              <legend className="text-xs font-medium text-slate-300">Requested new flag state</legend>
              <div className="grid grid-cols-2 gap-2.5">
                <label className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-xs font-medium text-slate-200 cursor-pointer">
                  <input
                    type="radio"
                    name="proposed_enabled"
                    checked={formState.proposed_enabled === true}
                    onChange={() => {
                      setBackendAssessment(null);
                      setFormState({ ...formState, proposed_enabled: true });
                    }}
                  />
                  <span>Enable (ON)</span>
                </label>
                <label className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-xs font-medium text-slate-200 cursor-pointer">
                  <input
                    type="radio"
                    name="proposed_enabled"
                    checked={formState.proposed_enabled === false}
                    onChange={() => {
                      setBackendAssessment(null);
                      setFormState({ ...formState, proposed_enabled: false });
                    }}
                  />
                  <span>Disable (OFF)</span>
                </label>
              </div>
            </fieldset>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <label htmlFor={valueInputId} className="block text-xs font-medium text-slate-300">
                  Requested value (optional)
                </label>
                <input
                  id={valueInputId}
                  name="proposed_value"
                  type="text"
                  value={formState.proposed_value}
                  onChange={(e) => {
                    setBackendAssessment(null);
                    setFormState({ ...formState, proposed_value: e.target.value });
                  }}
                  placeholder="e.g. v2"
                  autoCorrect="off"
                  spellCheck={false}
                  className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm font-mono text-slate-100 placeholder-slate-500"
                />
              </div>
              <div className="space-y-1.5">
                <label htmlFor={requesterId} className="block text-xs font-medium text-slate-300">
                  Requester
                </label>
                <input
                  id={requesterId}
                  name="requester"
                  type="text"
                  value={formState.requester}
                  onChange={(e) => setFormState({ ...formState, requester: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label htmlFor={reasonId} className="block text-xs font-medium text-slate-300">
                Release justification <span aria-hidden="true" className="text-rose-400">*</span>
              </label>
              <textarea
                id={reasonId}
                name="reason"
                rows={3}
                required
                minLength={3}
                value={formState.reason}
                onChange={(e) => setFormState({ ...formState, reason: e.target.value })}
                placeholder="Document rollout context, verification checks, or rollback plan..."
                className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700/80 text-sm text-slate-100 placeholder-slate-500"
              />
            </div>

            {/* Release Preview & Deterministic Risk Box */}
            <div className="rounded-xl bg-[#080B12] border border-slate-800 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                  <Eye className="w-3.5 h-3.5 text-indigo-400" aria-hidden="true" />
                  <span>Release Preview &amp; Risk</span>
                </span>
                <div className="flex items-center gap-2">
                  <StatusBadge status={activeRiskLevel} />
                  <button
                    type="button"
                    onClick={handleRunBackendAssessment}
                    disabled={!formState.flag_name.trim() || assessingBackend}
                    className="px-2 py-1 rounded bg-[#121826] hover:bg-slate-800 border border-slate-700 text-[11px] font-medium text-indigo-300 disabled:opacity-40"
                  >
                    {assessingBackend ? 'Checking...' : 'Check Server Risk'}
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-2 pt-1 text-xs">
                <div className="rounded-lg bg-[#0D121D] border border-slate-800/80 p-2.5 space-y-1">
                  <span className="block text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                    Existing {ENVIRONMENT_LABELS[formState.target_env]}
                  </span>
                  {currentTargetState ? (
                    <FlagStatePill state={currentTargetState} />
                  ) : (
                    <span className="text-[11px] text-slate-500 font-mono">Unverified</span>
                  )}
                </div>

                <ArrowRight className="w-4 h-4 text-slate-500 shrink-0" aria-hidden="true" />

                <div className="rounded-lg bg-[#0D121D] border border-indigo-500/30 p-2.5 space-y-1">
                  <span className="block text-[10px] uppercase tracking-wider text-indigo-400 font-semibold">
                    Requested New Value
                  </span>
                  <FlagStatePill
                    state={{
                      present: true,
                      enabled: formState.proposed_enabled,
                      value: formState.proposed_value.trim() || null,
                    }}
                  />
                </div>
              </div>

              {backendAssessment ? (
                <p className="text-xs text-slate-300 leading-relaxed pt-1">
                  <strong className="text-indigo-300 font-medium">Server Verdict: </strong>
                  {backendAssessment.plain_english_explanation}
                </p>
              ) : (
                <ul className="space-y-1 pt-1 text-xs text-slate-400">
                  {liveRisk.factors.map((factor, idx) => (
                    <li key={idx} className="flex items-start gap-1.5">
                      <ShieldAlert
                        className={`w-3.5 h-3.5 shrink-0 mt-0.5 ${
                          factor.severity === 'high'
                            ? 'text-rose-400'
                            : factor.severity === 'medium'
                            ? 'text-amber-400'
                            : 'text-blue-400'
                        }`}
                        aria-hidden="true"
                      />
                      <span>{factor.text}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 px-4 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium inline-flex items-center justify-center gap-2 transition-colors disabled:opacity-50"
            >
              <Send className="w-4 h-4" aria-hidden="true" />
              <span>{submitting ? 'Submitting Request...' : 'Submit for Human Approval'}</span>
            </button>
          </form>
        </section>

        {/* Right Column: Approval, Execution & Rollback Queue */}
        <section className="xl:col-span-7 space-y-4">
          <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 px-5 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Release &amp; Approval Queue</h2>
              <p className="text-xs text-slate-400">
                Approved changes execute via Flagsmith API and verify by live read-back
              </p>
            </div>
            <div
              className="inline-flex rounded-lg bg-[#080B12] border border-slate-800 p-1 gap-1 flex-wrap"
              role="group"
              aria-label="Filter releases by status"
            >
              {[
                { id: 'ALL', label: 'All' },
                { id: 'PENDING', label: 'Pending' },
                { id: 'APPLIED', label: 'Applied' },
                { id: 'FAILED', label: 'Failed' },
                { id: 'ROLLED_BACK', label: 'Rolled Back' },
                { id: 'REJECTED', label: 'Rejected' },
              ].map((st) => (
                <button
                  key={st.id}
                  type="button"
                  aria-pressed={statusFilter === st.id}
                  onClick={() => setStatusFilter(st.id)}
                  className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                    statusFilter === st.id
                      ? 'bg-indigo-600 text-white'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {st.label}
                </button>
              ))}
            </div>
          </div>

          {filteredApprovals.length === 0 ? (
            <EmptyState
              icon={Lock}
              title={
                approvals.length === 0
                  ? 'No release requests yet'
                  : `No requests matching status`
              }
              description="Submit a release request from the form or promote a flag from the Environment Matrix or Configuration Diff views."
            />
          ) : (
            <div className="space-y-3">
              {filteredApprovals.map((req) => {
                const reqRiskLevel =
                  req.risk_level ||
                  assessReleaseRisk({
                    flagName: req.flag_name,
                    sourceEnv: req.source_env,
                    targetEnv: req.target_env,
                    proposedEnabled: req.proposed_enabled,
                    proposedValue: req.proposed_value || '',
                    comparisons,
                    flagsmithReachable,
                  }).level;

                const canRollback =
                  req.status === 'APPLIED' &&
                  req.previous_present === true &&
                  req.previous_enabled !== null &&
                  req.previous_enabled !== undefined;

                return (
                  <article
                    key={req.id}
                    className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-4"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-xs font-mono text-slate-500">#{req.id}</span>
                          <code className="text-sm font-mono font-semibold text-slate-100">
                            {req.flag_name}
                          </code>
                          <StatusBadge status={req.status} />
                          <StatusBadge status={reqRiskLevel} />
                        </div>
                        <p className="text-xs text-slate-400">
                          Requested by <strong className="text-slate-200">{req.requester}</strong> ·{' '}
                          <time dateTime={req.created_at}>{formatDateTime(req.created_at)}</time>
                        </p>
                      </div>

                      <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#080B12] border border-slate-800 text-xs font-medium text-slate-300 shrink-0 self-start">
                        <span className="capitalize">{req.source_env}</span>
                        <ArrowRight className="w-3.5 h-3.5 text-indigo-400" aria-hidden="true" />
                        <span className="capitalize text-indigo-300">{req.target_env}</span>
                      </div>
                    </div>

                    {/* Stored Previous State vs Requested / Verified State */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-lg bg-[#080B12] border border-slate-800/90 p-3.5">
                      <div className="space-y-1">
                        <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                          Previous {req.target_env} state
                        </span>
                        {req.previous_present ? (
                          <FlagStatePill
                            state={{
                              present: true,
                              enabled: req.previous_enabled,
                              value: req.previous_value,
                            }}
                          />
                        ) : (
                          <span className="text-xs font-mono text-slate-500">
                            {req.previous_present === false ? 'Not present before release' : 'Unverified at request time'}
                          </span>
                        )}
                      </div>
                      <div className="space-y-1">
                        <span className="block text-[10px] font-semibold uppercase tracking-wider text-indigo-400">
                          {req.status === 'APPLIED' ? 'Verified in Flagsmith' : 'Requested new state'}
                        </span>
                        <FlagStatePill
                          state={{
                            present: true,
                            enabled:
                              req.status === 'APPLIED' && req.verified_enabled !== null
                                ? req.verified_enabled
                                : req.proposed_enabled,
                            value:
                              req.status === 'APPLIED'
                                ? req.verified_value
                                : req.proposed_value || null,
                          }}
                        />
                      </div>
                    </div>

                    <div className="space-y-1 text-xs">
                      <p className="text-slate-300 leading-relaxed">
                        <span className="text-slate-500 font-medium">Justification: </span>
                        {req.reason}
                      </p>
                      {req.risk_summary && (
                        <p className="text-slate-400 leading-relaxed">
                          <span className="text-slate-500 font-medium">Risk Assessment: </span>
                          {req.risk_summary}
                        </p>
                      )}
                    </div>

                    {req.execution_error && (
                      <div className="rounded-lg bg-rose-950/30 border border-rose-500/30 p-3 flex items-start gap-2 text-xs text-rose-200">
                        <OctagonAlert className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
                        <span>{req.execution_error}</span>
                      </div>
                    )}

                    {/* Action Footers */}
                    {req.status === 'PENDING' && (
                      <div className="pt-3 border-t border-slate-800/80 flex items-center justify-end gap-2.5">
                        <button
                          type="button"
                          onClick={() => {
                            setReviewNotes('');
                            setConfirmProduction(false);
                            setReviewDialogError(null);
                            setReviewDialog({ request: req, action: 'REJECT' });
                          }}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 text-xs font-medium text-rose-300 transition-colors"
                        >
                          <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Reject</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setReviewNotes('');
                            setConfirmProduction(false);
                            setReviewDialogError(null);
                            setReviewDialog({ request: req, action: 'APPROVE' });
                          }}
                          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white transition-colors"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Approve &amp; Execute</span>
                        </button>
                      </div>
                    )}

                    {req.status !== 'PENDING' && (
                      <div className="pt-3 border-t border-slate-800/80 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-slate-400">
                        <div className="space-y-0.5">
                          <p>
                            Reviewed by <strong className="text-slate-200">{req.reviewed_by || 'System'}</strong>
                            {req.notes ? ` · "${req.notes}"` : ''}
                          </p>
                          {req.status === 'ROLLED_BACK' && req.rolled_back_by && (
                            <p className="text-indigo-300">
                              Rolled back by <strong>{req.rolled_back_by}</strong> on{' '}
                              {formatDateTime(req.rolled_back_at)}
                            </p>
                          )}
                        </div>

                        <div className="flex items-center gap-3">
                          {req.executed_at && (
                            <time dateTime={req.executed_at} className="tabular-nums text-slate-500">
                              {formatDateTime(req.executed_at)}
                            </time>
                          )}
                          {canRollback && (
                            <button
                              type="button"
                              onClick={() => {
                                setRollbackNotes('');
                                setConfirmRollback(false);
                                setConfirmRollbackProd(false);
                                setRollbackDialogError(null);
                                setRollbackDialog(req);
                              }}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/30 text-xs font-medium text-indigo-200 transition-colors"
                            >
                              <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                              <span>Rollback</span>
                            </button>
                          )}
                        </div>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>

      {/* Native <dialog>: Approve & Execute / Reject Confirmation */}
      <ConfirmDialog
        open={Boolean(reviewDialog)}
        title={
          reviewDialog?.action === 'APPROVE'
            ? `Approve & execute "${reviewDialog?.request?.flag_name}"?`
            : `Reject release for "${reviewDialog?.request?.flag_name}"?`
        }
        description={
          reviewDialog?.action === 'APPROVE'
            ? `Updates ${reviewDialog.request.target_env} in Flagsmith and re-reads live state to confirm.`
            : `Marks request #${reviewDialog?.request?.id} as rejected without modifying Flagsmith.`
        }
        confirmLabel={
          reviewDialog?.action === 'APPROVE' ? 'Approve & Execute in Flagsmith' : 'Confirm Rejection'
        }
        confirmVariant={reviewDialog?.action === 'APPROVE' ? 'success' : 'danger'}
        busy={reviewSubmitting}
        onClose={() => {
          setReviewDialogError(null);
          setReviewDialog(null);
        }}
        onConfirm={handleConfirmReview}
      >
        <div className="space-y-3">
          <div className="space-y-1.5">
            <label htmlFor={reviewerInputId} className="block text-xs font-medium text-slate-300">
              Reviewer name
            </label>
            <input
              id={reviewerInputId}
              type="text"
              value={reviewerName}
              onChange={(e) => setReviewerName(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700 text-sm text-slate-100"
            />
          </div>
          <div className="space-y-1.5">
            <label htmlFor={notesInputId} className="block text-xs font-medium text-slate-300">
              Audit review notes
            </label>
            <textarea
              id={notesInputId}
              rows={2}
              value={reviewNotes}
              onChange={(e) => setReviewNotes(e.target.value)}
              placeholder="Document sign-off rationale for the audit log..."
              className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700 text-sm text-slate-100 placeholder-slate-500"
            />
          </div>

          {reviewDialog?.action === 'APPROVE' &&
            reviewDialog?.request?.target_env === 'production' && (
              <div className="rounded-lg bg-rose-950/30 border border-rose-500/30 p-3 flex items-start gap-2.5">
                <input
                  id={prodConfirmId}
                  type="checkbox"
                  checked={confirmProduction}
                  onChange={(e) => {
                    setConfirmProduction(e.target.checked);
                    if (e.target.checked) setReviewDialogError(null);
                  }}
                  className="mt-0.5 w-4 h-4"
                />
                <label htmlFor={prodConfirmId} className="text-xs text-rose-200 cursor-pointer leading-relaxed">
                  I confirm this release targets <strong>Production</strong> and should be applied immediately to live Flagsmith.
                </label>
              </div>
            )}

          {reviewDialogError && (
            <p role="alert" className="rounded-lg bg-rose-950/40 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">
              {reviewDialogError}
            </p>
          )}
        </div>
      </ConfirmDialog>

      {/* Native <dialog>: Controlled Rollback Confirmation */}
      <ConfirmDialog
        open={Boolean(rollbackDialog)}
        title={`Roll back "${rollbackDialog?.flag_name}" in ${rollbackDialog?.target_env}?`}
        description="FlagPilot checks live Flagsmith first to ensure no concurrent changes occurred, then restores the previous state."
        confirmLabel="Confirm Rollback"
        confirmVariant="danger"
        busy={rollbackSubmitting}
        onClose={() => {
          setRollbackDialogError(null);
          setRollbackDialog(null);
        }}
        onConfirm={handleConfirmRollback}
      >
        {rollbackDialog && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3 rounded-lg bg-[#080B12] border border-slate-800 p-3 text-xs">
              <div>
                <span className="block text-[10px] uppercase text-slate-500 font-semibold mb-1">
                  Currently applied
                </span>
                <FlagStatePill
                  state={{
                    present: true,
                    enabled: rollbackDialog.verified_enabled,
                    value: rollbackDialog.verified_value,
                  }}
                />
              </div>
              <div>
                <span className="block text-[10px] uppercase text-indigo-400 font-semibold mb-1">
                  Restore previous
                </span>
                <FlagStatePill
                  state={{
                    present: true,
                    enabled: rollbackDialog.previous_enabled,
                    value: rollbackDialog.previous_value,
                  }}
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label htmlFor={rbActorId} className="block text-xs font-medium text-slate-300">
                Operator name
              </label>
              <input
                id={rbActorId}
                type="text"
                value={rollbackActor}
                onChange={(e) => setRollbackActor(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700 text-sm text-slate-100"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor={rbNotesId} className="block text-xs font-medium text-slate-300">
                Rollback reason
              </label>
              <textarea
                id={rbNotesId}
                rows={2}
                value={rollbackNotes}
                onChange={(e) => setRollbackNotes(e.target.value)}
                placeholder="Explain why this change is being rolled back..."
                className="w-full px-3 py-2 rounded-lg bg-[#080B12] border border-slate-700 text-sm text-slate-100 placeholder-slate-500"
              />
            </div>

            <div className="space-y-2 pt-1">
              <div className="flex items-start gap-2">
                <input
                  id={rbConfirmId}
                  type="checkbox"
                  checked={confirmRollback}
                  onChange={(e) => {
                    setConfirmRollback(e.target.checked);
                    if (e.target.checked) setRollbackDialogError(null);
                  }}
                  className="mt-0.5 w-4 h-4"
                />
                <label htmlFor={rbConfirmId} className="text-xs text-slate-200 cursor-pointer">
                  I confirm restoring the previous Flagsmith state recorded before Release #{rollbackDialog.id}.
                </label>
              </div>

              {rollbackDialog.target_env === 'production' && (
                <div className="rounded-lg bg-rose-950/30 border border-rose-500/30 p-3 flex items-start gap-2">
                  <input
                    id={rbProdConfirmId}
                    type="checkbox"
                    checked={confirmRollbackProd}
                    onChange={(e) => {
                      setConfirmRollbackProd(e.target.checked);
                      if (e.target.checked) setRollbackDialogError(null);
                    }}
                    className="mt-0.5 w-4 h-4"
                  />
                  <label htmlFor={rbProdConfirmId} className="text-xs text-rose-200 cursor-pointer">
                    I confirm executing this rollback in <strong>Production</strong>.
                  </label>
                </div>
              )}
            </div>

            {rollbackDialogError && (
              <p role="alert" className="rounded-lg bg-rose-950/40 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">
                {rollbackDialogError}
              </p>
            )}
          </div>
        )}
      </ConfirmDialog>
    </div>
  );
}
