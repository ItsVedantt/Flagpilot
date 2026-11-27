import React from 'react';
import {
  CheckCircle2,
  AlertTriangle,
  OctagonAlert,
  Clock,
  XCircle,
  ShieldAlert,
  ShieldCheck,
  MinusCircle,
  HelpCircle,
  RotateCcw,
} from 'lucide-react';

const STATUS_STYLES = {
  MATCH: {
    label: 'In Sync',
    classes: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25',
    Icon: CheckCircle2,
  },
  WARNING: {
    label: 'Drift Warning',
    classes: 'bg-amber-500/10 text-amber-300 border-amber-500/25',
    Icon: AlertTriangle,
  },
  CRITICAL_DRIFT: {
    label: 'Critical Drift',
    classes: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
    Icon: OctagonAlert,
  },
  PENDING: {
    label: 'Pending Review',
    classes: 'bg-amber-500/10 text-amber-300 border-amber-500/25',
    Icon: Clock,
  },
  APPROVED: {
    label: 'Approved',
    classes: 'bg-blue-500/10 text-blue-300 border-blue-500/25',
    Icon: CheckCircle2,
  },
  APPLIED: {
    label: 'Applied & Verified',
    classes: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25',
    Icon: CheckCircle2,
  },
  FAILED: {
    label: 'Execution Failed',
    classes: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
    Icon: OctagonAlert,
  },
  ROLLED_BACK: {
    label: 'Rolled Back',
    classes: 'bg-indigo-500/10 text-indigo-300 border-indigo-500/25',
    Icon: RotateCcw,
  },
  REJECTED: {
    label: 'Rejected',
    classes: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
    Icon: XCircle,
  },
  HIGH: {
    label: 'High Risk',
    classes: 'bg-rose-500/10 text-rose-300 border-rose-500/30',
    Icon: ShieldAlert,
  },
  MEDIUM: {
    label: 'Medium Risk',
    classes: 'bg-amber-500/10 text-amber-300 border-amber-500/25',
    Icon: AlertTriangle,
  },
  LOW: {
    label: 'Low Risk',
    classes: 'bg-blue-500/10 text-blue-300 border-blue-500/25',
    Icon: ShieldCheck,
  },
  UNKNOWN: {
    label: 'Unknown',
    classes: 'bg-slate-800/90 text-amber-300 border-amber-500/30',
    Icon: HelpCircle,
  },
};

export function StatusBadge({ status, labelOverride }) {
  const config = STATUS_STYLES[status] || {
    label: status || 'Unknown',
    classes: 'bg-slate-800 text-slate-300 border-slate-700',
    Icon: MinusCircle,
  };
  const Icon = config.Icon;

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs font-medium whitespace-nowrap ${config.classes}`}
    >
      <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
      <span>{labelOverride || config.label}</span>
    </span>
  );
}

export function FlagStatePill({ state }) {
  if (!state || !state.present) {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-slate-500 font-mono">
        <MinusCircle className="w-3.5 h-3.5 text-slate-600 shrink-0" aria-hidden="true" />
        <span>Not present</span>
      </span>
    );
  }

  return (
    <div className="inline-flex flex-col items-end sm:items-start gap-1">
      <span
        className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-xs font-medium border ${
          state.enabled
            ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25'
            : 'bg-slate-800/80 text-slate-400 border-slate-700/80'
        }`}
      >
        <span
          className={`w-1.5 h-1.5 rounded-full ${state.enabled ? 'bg-emerald-400' : 'bg-slate-500'}`}
          aria-hidden="true"
        />
        <span>{state.enabled ? 'Enabled' : 'Disabled'}</span>
      </span>
      {state.value && (
        <code
          className="text-[11px] font-mono text-slate-400 bg-slate-900/90 border border-slate-800 px-1.5 py-0.5 rounded max-w-[160px] truncate"
          title={state.value}
        >
          {state.value}
        </code>
      )}
    </div>
  );
}
