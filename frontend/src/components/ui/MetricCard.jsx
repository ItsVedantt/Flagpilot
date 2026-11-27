import React from 'react';

const ACCENT_MAP = {
  indigo: 'text-indigo-400 bg-indigo-500/10 border-indigo-500/20',
  blue: 'text-blue-400 bg-blue-500/10 border-blue-500/20',
  emerald: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20',
  amber: 'text-amber-400 bg-amber-500/10 border-amber-500/20',
  rose: 'text-rose-400 bg-rose-500/10 border-rose-500/20',
};

export default function MetricCard({
  label,
  value,
  subtext,
  icon: Icon,
  accent = 'indigo',
  loading = false,
}) {
  const accentClasses = ACCENT_MAP[accent] || ACCENT_MAP.indigo;

  return (
    <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 flex items-start justify-between gap-4">
      <div className="min-w-0">
        <p className="text-xs font-medium text-slate-400 tracking-wide uppercase">{label}</p>
        {loading ? (
          <div className="h-8 w-20 bg-slate-800/80 rounded animate-pulse mt-2" />
        ) : (
          <p className="text-2xl font-semibold text-slate-100 mt-1.5 tabular-nums tracking-tight">
            {value}
          </p>
        )}
        {subtext && <p className="text-xs text-slate-400 mt-1 truncate">{subtext}</p>}
      </div>
      {Icon && (
        <div className={`w-10 h-10 rounded-lg border flex items-center justify-center shrink-0 ${accentClasses}`}>
          <Icon className="w-5 h-5" aria-hidden="true" />
        </div>
      )}
    </div>
  );
}
