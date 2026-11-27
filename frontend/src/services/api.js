import axios from 'axios';

// In Vite dev mode, empty baseURL routes /api/* through the Vite proxy to 127.0.0.1:8080
// (avoids IPv6 localhost vs IPv4 127.0.0.1 connection stalls on Windows).
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? '' : 'http://127.0.0.1:8080');

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000,
});

export const api = {
  // Health check
  getHealth: async () => {
    const res = await apiClient.get('/api/health');
    return res.data;
  },

  // Environments
  getEnvironments: async () => {
    const res = await apiClient.get('/api/flags/environments');
    return res.data;
  },

  // Flag drift comparison & deterministic safety verdict
  compareFlags: async () => {
    const res = await apiClient.get('/api/flags/compare');
    return res.data;
  },

  getSafetyReport: async () => {
    const res = await apiClient.get('/api/flags/safety-report');
    return res.data;
  },

  assessRelease: async (payload) => {
    const res = await apiClient.post('/api/flags/assess-release', payload);
    return res.data;
  },

  // Approvals, Controlled Release Execution & Rollback
  getApprovals: async () => {
    const res = await apiClient.get('/api/approvals');
    return res.data;
  },

  createApproval: async (approvalData) => {
    const res = await apiClient.post('/api/approvals', approvalData);
    return res.data;
  },

  actionApproval: async (id, actionData) => {
    const res = await apiClient.post(`/api/approvals/${id}/action`, actionData);
    return res.data;
  },

  rollbackApproval: async (id, rollbackData) => {
    const res = await apiClient.post(`/api/approvals/${id}/rollback`, rollbackData);
    return res.data;
  },

  // Audit Logs
  getAuditLogs: async () => {
    const res = await apiClient.get('/api/approvals/audit-logs');
    return res.data;
  },

  // Optional Read-Only AI Release Advisor
  getAdvisorStatus: async () => {
    const res = await apiClient.get('/api/advisor/status');
    return res.data;
  },

  analyzeReleaseAdvice: async (payload = {}) => {
    const res = await apiClient.post('/api/advisor/analyze', payload, { timeout: 30000 });
    return res.data;
  },
};

export default api;
