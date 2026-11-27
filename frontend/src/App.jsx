import React, { useCallback, useEffect, useState } from 'react';
import api from './services/api';
import Sidebar from './components/layout/Sidebar';
import TopBar from './components/layout/TopBar';
import { ErrorBanner } from './components/ui/StateBanner';
import OverviewView from './components/views/OverviewView';
import EnvironmentMatrixView from './components/views/EnvironmentMatrixView';
import ConfigurationDiffView from './components/views/ConfigurationDiffView';
import ReleaseCenterView from './components/views/ReleaseCenterView';
import AdvisorView from './components/views/AdvisorView';
import AuditTimelineView from './components/views/AuditTimelineView';
import SettingsView from './components/views/SettingsView';

export default function App() {
  const [activeView, setActiveView] = useState('overview');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [health, setHealth] = useState(null);
  const [advisorStatus, setAdvisorStatus] = useState(null);
  const [environments, setEnvironments] = useState([]);
  const [comparison, setComparison] = useState(null);
  const [approvals, setApprovals] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [backendError, setBackendError] = useState(null);
  const [lastUpdated, setLastUpdated] = useState(null);

  // Staged promotion draft passed from Overview / Matrix / Diff into Release Center
  const [draftRequest, setDraftRequest] = useState(null);
  const [draftVersion, setDraftVersion] = useState(0);

  const loadWorkspaceData = useCallback(async () => {
    const [healthRes, advisorRes, compareRes, approvalsRes, logsRes] =
      await Promise.allSettled([
        api.getHealth(),
        api.getAdvisorStatus(),
        api.compareFlags(),
        api.getApprovals(),
        api.getAuditLogs(),
      ]);

    const allFailed = [healthRes, advisorRes, compareRes, approvalsRes, logsRes].every(
      (r) => r.status === 'rejected'
    );

    if (allFailed) {
      const reason = healthRes.reason?.message || 'Unable to reach FlagPilot backend';
      setBackendError(
        `${reason}. Ensure FastAPI is running on ${import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8080'}.`
      );
      return;
    }

    const failedRequests = [
      ['health check', healthRes],
      ['flag comparison', compareRes],
      ['approval queue', approvalsRes],
      ['audit logs', logsRes],
    ].filter(([, result]) => result.status === 'rejected');

    if (failedRequests.length > 0) {
      const summary = failedRequests
        .map(([label, result]) => {
          const detail = result.reason?.response?.data?.detail || result.reason?.message || 'request failed';
          return `${label} (${detail})`;
        })
        .join('; ');
      setBackendError(`One or more backend API requests failed: ${summary}`);
    } else {
      setBackendError(null);
    }

    if (healthRes.status === 'fulfilled') setHealth(healthRes.value);
    if (advisorRes.status === 'fulfilled') setAdvisorStatus(advisorRes.value);
    if (compareRes.status === 'fulfilled') {
      setComparison(compareRes.value);
      if (Array.isArray(compareRes.value?.environments)) {
        setEnvironments(compareRes.value.environments);
      }
    } else {
      try {
        const fallbackEnvs = await api.getEnvironments();
        setEnvironments(fallbackEnvs);
      } catch {
        // Primary compare error already surfaced above
      }
    }
    if (approvalsRes.status === 'fulfilled') setApprovals(approvalsRes.value);
    if (logsRes.status === 'fulfilled') setAuditLogs(logsRes.value);
    setLastUpdated(new Date().toISOString());
  }, []);

  const handleManualRefresh = useCallback(async () => {
    setLoading(true);
    try {
      await loadWorkspaceData();
    } finally {
      setLoading(false);
    }
  }, [loadWorkspaceData]);

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        await loadWorkspaceData();
      } finally {
        if (active) setLoading(false);
      }
    }
    init();

    const interval = setInterval(() => {
      api
        .getHealth()
        .then((data) => {
          if (active) setHealth(data);
        })
        .catch(() => {});
    }, 15000);

    return () => {
      active = false;
      clearInterval(interval);
    };
  }, [loadWorkspaceData]);

  const handleStagePromotion = (draft) => {
    setDraftRequest(draft);
    setDraftVersion((v) => v + 1);
    setActiveView('release');
  };

  const handleCreateApproval = async (payload) => {
    await api.createApproval(payload);
    await loadWorkspaceData();
  };

  const handleActionApproval = async (id, actionData) => {
    try {
      const updated = await api.actionApproval(id, actionData);
      await loadWorkspaceData();
      return updated;
    } catch (err) {
      await loadWorkspaceData();
      throw err;
    }
  };

  const handleRollbackApproval = async (id, rollbackData) => {
    try {
      const updated = await api.rollbackApproval(id, rollbackData);
      await loadWorkspaceData();
      return updated;
    } catch (err) {
      await loadWorkspaceData();
      throw err;
    }
  };

  const pendingApprovalsCount = approvals.filter((a) => a.status === 'PENDING').length;
  const flagsmithReachable =
    comparison?.flagsmith_health?.reachable ?? health?.flagsmith_instance?.reachable ?? false;

  return (
    <div className="min-h-dvh bg-[#080B12] text-slate-100">
      <a
        href="#main-content"
        className="visually-hidden fixed top-3 left-3 z-50 px-3 py-2 rounded-lg bg-indigo-600 text-white text-xs font-semibold"
      >
        Skip to main content
      </a>

      <Sidebar
        activeView={activeView}
        onNavigate={setActiveView}
        pendingApprovalsCount={pendingApprovalsCount}
        projectName={comparison?.project?.name}
        flagsmithReachable={flagsmithReachable}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="lg:pl-64 flex flex-col min-h-dvh">
        <TopBar
          activeView={activeView}
          health={health}
          lastUpdated={lastUpdated}
          loading={loading}
          onRefresh={handleManualRefresh}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
        />

        <main id="main-content" tabIndex={-1} className="flex-1 px-4 sm:px-6 lg:px-8 py-6 max-w-[1440px] w-full mx-auto space-y-6">
          {backendError && (
            <ErrorBanner
              title="FlagPilot Backend Unreachable"
              message={backendError}
              onRetry={handleManualRefresh}
            />
          )}

          {activeView === 'overview' && (
            <OverviewView
              loading={loading}
              comparison={comparison}
              environments={environments}
              approvals={approvals}
              auditLogs={auditLogs}
              onNavigate={setActiveView}
              onStagePromotion={handleStagePromotion}
            />
          )}

          {activeView === 'matrix' && (
            <EnvironmentMatrixView
              loading={loading}
              comparison={comparison}
              onNavigate={setActiveView}
              onStagePromotion={handleStagePromotion}
            />
          )}

          {activeView === 'diff' && (
            <ConfigurationDiffView
              loading={loading}
              comparison={comparison}
              onNavigate={setActiveView}
              onStagePromotion={handleStagePromotion}
            />
          )}

          {activeView === 'release' && (
            <ReleaseCenterView
              key={draftVersion}
              comparison={comparison}
              approvals={approvals}
              draftRequest={draftRequest}
              onClearDraft={() => setDraftRequest(null)}
              onCreateApproval={handleCreateApproval}
              onActionApproval={handleActionApproval}
              onRollbackApproval={handleRollbackApproval}
            />
          )}

          {activeView === 'advisor' && (
            <AdvisorView
              comparison={comparison}
              advisorStatus={advisorStatus}
              onNavigate={setActiveView}
              onStagePromotion={handleStagePromotion}
            />
          )}

          {activeView === 'audit' && (
            <AuditTimelineView loading={loading} auditLogs={auditLogs} />
          )}

          {activeView === 'settings' && (
            <SettingsView
              health={health}
              advisorStatus={advisorStatus}
              environments={environments}
              comparison={comparison}
              loading={loading}
              onRefresh={handleManualRefresh}
            />
          )}
        </main>
      </div>
    </div>
  );
}
