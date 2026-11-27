import React, { useState } from 'react';
import {
  Server,
  Database,
  KeyRound,
  CheckCircle2,
  XCircle,
  Copy,
  Check,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';

function CopyCommandBlock({ label, command }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard API may be blocked in non-HTTPS contexts; ignore silently
    }
  };

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-slate-300">{label}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 text-slate-400 hover:text-slate-200 transition-colors"
        >
          {copied ? (
            <>
              <Check className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
              <span className="text-emerald-300">Copied</span>
            </>
          ) : (
            <>
              <Copy className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="p-3.5 rounded-lg bg-[#080B12] border border-slate-800 font-mono text-xs text-indigo-300 overflow-x-auto">
        {command}
      </pre>
    </div>
  );
}

export default function SettingsView({ health, advisorStatus, environments = [], comparison, loading, onRefresh }) {
  const apiBase =
    import.meta.env.VITE_API_BASE_URL ||
    (import.meta.env.DEV ? 'Vite proxy -> http://127.0.0.1:8080' : 'http://127.0.0.1:8080');
  const instanceHealth = comparison?.flagsmith_health || health?.flagsmith_instance;
  const envKeysConfigured = health?.environments_configured || {};
  const mgmtConfigured = health?.management_token_configured ?? false;

  const credentialRows = [
    { keyName: 'FLAGSMITH_DEV_KEY', scope: 'Development (X-Environment-Key)', configured: Boolean(envKeysConfigured.development) },
    { keyName: 'FLAGSMITH_STAGING_KEY', scope: 'Staging (X-Environment-Key)', configured: Boolean(envKeysConfigured.staging) },
    { keyName: 'FLAGSMITH_PROD_KEY', scope: 'Production (X-Environment-Key)', configured: Boolean(envKeysConfigured.production) },
    { keyName: 'FLAGSMITH_API_TOKEN', scope: 'Server-side Management API (Api-Key)', configured: Boolean(mgmtConfigured) },
    {
      keyName: 'AI_API_KEY',
      scope: advisorStatus
        ? `Release Advisor (${advisorStatus.active_provider} · ${advisorStatus.active_mode === 'llm' ? advisorStatus.model : 'rule-based fallback ready'})`
        : 'Optional Release Advisor LLM Key (falls back to deterministic rules when omitted)',
      configured: Boolean(advisorStatus?.llm_api_key_configured),
    },
  ];

  return (
    <div className="space-y-6 max-w-5xl">
      {/* Live Health & Connectivity Diagnostics */}
      <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Database className="w-4 h-4 text-blue-400" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-slate-100">FlagPilot Backend</h2>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-xs font-medium ${
                health?.status === 'healthy'
                  ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
                  : 'bg-rose-500/10 border-rose-500/25 text-rose-300'
              }`}
            >
              {health?.status === 'healthy' ? 'Healthy' : 'Offline'}
            </span>
          </div>
          <dl className="space-y-1.5 text-xs">
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">API URL</dt>
              <dd className="font-mono text-slate-200">{apiBase}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">API Version</dt>
              <dd className="font-mono text-slate-200">{health?.version || '—'}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">SQLite Store</dt>
              <dd className="font-mono text-slate-200">{health?.database || '—'}</dd>
            </div>
          </dl>
        </div>

        <div className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Server className="w-4 h-4 text-indigo-400" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-slate-100">Self-Hosted Flagsmith</h2>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-xs font-medium ${
                instanceHealth?.reachable
                  ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
                  : 'bg-amber-500/10 border-amber-500/25 text-amber-300'
              }`}
            >
              {instanceHealth?.reachable ? 'Reachable' : 'Unreachable'}
            </span>
          </div>
          <dl className="space-y-1.5 text-xs">
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">Health Probe</dt>
              <dd className="font-mono text-slate-200 truncate">{instanceHealth?.url || 'http://localhost:8000/health'}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">HTTP Status</dt>
              <dd className="font-mono text-slate-200">{instanceHealth?.status_code ?? 'None'}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">Active Project</dt>
              <dd className="font-mono text-slate-200">{comparison?.project?.name || 'Not loaded'}</dd>
            </div>
          </dl>
          {instanceHealth?.error && (
            <p className="text-[11px] text-amber-200/85 bg-amber-950/30 border border-amber-500/25 rounded-lg p-2 break-words">
              {instanceHealth.error}
            </p>
          )}
        </div>
      </section>

      {/* Credential Posture (Boolean status only — zero secret exposure) */}
      <section className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-indigo-400" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-slate-100">Backend Credential Status</h2>
            </div>
            <p className="text-xs text-slate-400">
              Secrets stay exclusively in <code className="text-indigo-300">backend/.env</code> and are never exposed to the browser.
            </p>
          </div>
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#121826] hover:bg-slate-800 border border-slate-700/80 text-xs font-medium text-slate-200 transition-colors disabled:opacity-50 self-start"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>Re-test Connection</span>
          </button>
        </div>

        <div className="divide-y divide-slate-800/70 border border-slate-800/80 rounded-lg bg-[#080B12]">
          {credentialRows.map((row) => (
            <div key={row.keyName} className="px-4 py-3 flex items-center justify-between gap-4 text-xs">
              <div>
                <code className="font-mono font-medium text-slate-200">{row.keyName}</code>
                <p className="text-slate-500 mt-0.5">{row.scope}</p>
              </div>
              {row.configured ? (
                <span className="inline-flex items-center gap-1.5 text-emerald-300 font-medium">
                  <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Configured</span>
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-slate-400 font-medium">
                  <XCircle className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
                  <span>Not Configured</span>
                </span>
              )}
            </div>
          ))}
        </div>

        {/* Discovered Environment Governance Metadata */}
        {environments.some((e) => e.flagsmith_env_id !== null) && (
          <div className="pt-2 space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-indigo-400" aria-hidden="true" />
              <span>Flagsmith Environment Policies</span>
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {environments.map((env) => (
                <div key={env.id} className="rounded-lg bg-[#080B12] border border-slate-800/80 p-3 text-xs space-y-1">
                  <p className="font-semibold text-slate-200">{env.name}</p>
                  <p className="text-slate-400">Env ID: <span className="font-mono text-slate-200">{env.flagsmith_env_id ?? '—'}</span></p>
                  <p className="text-slate-400">Versioning v2: <span className="font-mono text-slate-200">{String(env.use_v2_feature_versioning ?? '—')}</span></p>
                  <p className="text-slate-400">Min approvals: <span className="font-mono text-slate-200">{env.minimum_change_request_approvals ?? '—'}</span></p>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Docker & Seeding Commands */}
      <section className="rounded-xl bg-[#0D121D] border border-slate-800/90 p-5 space-y-4">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Self-Hosted Flagsmith Runbook</h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Run these commands on your workstation to start the official Flagsmith Docker stack and seed your environments.
          </p>
        </div>

        <CopyCommandBlock
          label="1. Launch Official Flagsmith Docker Compose (Port 8000)"
          command={`cd docker\ndocker compose up -d`}
        />

        <CopyCommandBlock
          label="2. Create Environments & 5 Sample Flags"
          command={`cd backend\npython scripts/setup_flagsmith.py --email <your-email> --password <your-password> --write-env`}
        />
      </section>
    </div>
  );
}
