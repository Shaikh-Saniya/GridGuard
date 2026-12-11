const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '');

async function fetchJson(endpoint, options = {}) {
  const token = localStorage.getItem('gridguard_token');
  const headers = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let errorMsg = `API call failed: ${response.statusText}`;
    try {
      const errData = await response.json();
      const detail = errData.detail;
      errorMsg = errData.error?.message
        || (typeof detail === 'string' ? detail : detail?.message)
        || errorMsg;
    } catch {
      // Ignore non-JSON error bodies and keep HTTP status message.
    }
    throw new Error(errorMsg);
  }

  return response.json();
}

export const api = {
  // Auth
  login: (credentials) => fetchJson('/auth/login', { method: 'POST', body: JSON.stringify(credentials) }),
  register: (userData) => fetchJson('/auth/register', { method: 'POST', body: JSON.stringify(userData) }),
  getMe: () => fetchJson('/auth/me'),

  // Dashboard
  getDashboardSummary: (transformerId, range = '7 Days') => 
    fetchJson(`/dashboard/summary?range=${encodeURIComponent(range)}${transformerId ? `&transformer_id=${encodeURIComponent(transformerId)}` : ''}`),

  // Transformers
  getTransformers: () => fetchJson('/transformers'),
  getTransformerById: (id) => fetchJson(`/transformers/${id}`),
  getTransformerHealth: (transformerId) =>
    fetchJson(`/transformer/health${transformerId ? `?transformer_id=${encodeURIComponent(transformerId)}` : ''}`),
  getTransformerOverview: (transformerId) =>
    fetchJson(`/transformer/overview${transformerId ? `?transformer_id=${encodeURIComponent(transformerId)}` : ''}`),
  getTransformerAssets: () => fetchJson('/transformer/assets'),
  getTransformerRules: () => fetchJson('/transformer/rules/status'),
  getTransformerModelStatus: () => fetchJson('/transformer/model/status'),
  getTransformerIncidents: () => fetchJson('/transformer/incidents'),
  getTransformerIncident: (incidentId) => fetchJson(`/transformer/incidents/${encodeURIComponent(incidentId)}`),
  getTransformerDemoCases: () => fetchJson('/transformer/demo/cases'),
  getTransformerLayer2History: (transformerId, limit = 96) =>
    fetchJson(`/transformer/layer2/history?limit=${limit}${transformerId ? `&transformer_id=${encodeURIComponent(transformerId)}` : ''}`),

  // Transformer replay
  getReplayCases: () => fetchJson('/replay/cases'),
  uploadReplayCsv: async (file) => {
    const token = localStorage.getItem('gridguard_token');
    const response = await fetch(`${API_BASE_URL}/replay/cases/upload`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      body: (() => {
        const form = new FormData();
        form.append('file', file);
        return form;
      })(),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = body.detail || {};
      const errors = Array.isArray(detail.errors) ? detail.errors : [];
      throw new Error(
        errors.length
          ? `${detail.message || 'Upload rejected'}: ${errors.slice(0, 4).join(' | ')}${errors.length > 4 ? ` (+${errors.length - 4} more)` : ''}`
          : detail.message || detail || `CSV upload failed (${response.status})`,
      );
    }
    return body;
  },
  getActiveReplay: (deviceId = 'T1') =>
    fetchJson(`/replay/active?device_id=${encodeURIComponent(deviceId)}`),
  startReplay: (payload) => fetchJson('/replay/start', { method: 'POST', body: JSON.stringify(payload) }),
  getReplayStatus: (runId) => fetchJson(`/replay/${encodeURIComponent(runId)}/status`),
  getReplayEvents: (runId, afterSeq = 0) =>
    fetchJson(`/replay/${encodeURIComponent(runId)}/events?after_seq=${afterSeq}`),
  pauseReplay: (runId) => fetchJson(`/replay/${encodeURIComponent(runId)}/pause`, { method: 'POST' }),
  resumeReplay: (runId) => fetchJson(`/replay/${encodeURIComponent(runId)}/resume`, { method: 'POST' }),
  stepReplay: (runId) => fetchJson(`/replay/${encodeURIComponent(runId)}/step`, { method: 'POST' }),
  stopReplay: (runId) => fetchJson(`/replay/${encodeURIComponent(runId)}/stop`, { method: 'POST' }),
  resetReplay: (runId) => fetchJson(`/replay/${encodeURIComponent(runId)}/reset`, { method: 'POST' }),
  setReplaySpeed: (runId, speed) =>
    fetchJson(`/replay/${encodeURIComponent(runId)}/speed`, { method: 'POST', body: JSON.stringify({ speed }) }),

  // Telemetry & History
  getTelemetryHistory: (id, _range = '24h', limit = 100) =>
    fetchJson(`/transformers/${encodeURIComponent(id)}/telemetry?limit=${limit}`),
  postTelemetry: (payload) => fetchJson('/telemetry', { method: 'POST', body: JSON.stringify(payload) }),

  // Environmental / El Niño
  getEnvironmentSummary: () => fetchJson('/environment/summary'),
  getEnvironmentCurrent: () => fetchJson('/environment/current'),
  getEnsoStatus: () => fetchJson('/environment/enso'),
  getEnvironmentHistory: () => fetchJson('/environment/history'),

  // Thermal Stress
  getThermalStress: (transformerId, range = '7 Days') => 
    fetchJson(`/thermal-stress?range=${encodeURIComponent(range)}${transformerId ? `&transformer_id=${transformerId}` : ''}`),

  // AI Anomaly Detection
  getAnomalyStatus: (transformerId) => 
    fetchJson(`/anomaly${transformerId ? `?transformer_id=${transformerId}` : ''}`),

  // Predictive Maintenance
  getMaintenanceRecommendations: (transformerId) => 
    fetchJson(`/maintenance${transformerId ? `?transformer_id=${transformerId}` : ''}`),

  // Alerts
  getAlerts: (transformerId, acknowledged) => {
    let q = [];
    if (transformerId) q.push(`transformer_id=${transformerId}`);
    if (acknowledged !== undefined) q.push(`acknowledged=${acknowledged}`);
    return fetchJson(`/alerts${q.length ? '?' + q.join('&') : ''}`);
  },
  acknowledgeAlert: (alertId) => fetchJson(`/alerts/${alertId}/acknowledge`, { method: 'PATCH' }),

  // Reports
  getReports: () => fetchJson('/reports'),
  createCustomReport: (data) => fetchJson('/reports', { method: 'POST', body: JSON.stringify(data) }),
  getDownloadUrl: (reportId) => `${API_BASE_URL}/reports/${reportId}/download`,
  getStandardDownloadUrl: (type) => `${API_BASE_URL}/reports/${type}/download`,

  // Dev Simulator & Simulation Engine
  triggerSimulateTick: (transformerId = 'TX-101') => 
    fetchJson(`/dev/simulate?transformer_id=${transformerId}`, { method: 'POST' }),

  // Data Simulation Mode (Part 1, 2, 9)
  injectSimulationData: (payload) => fetchJson('/simulation/inject', { method: 'POST', body: JSON.stringify(payload) }),
  runScenarioSequence: (payload) => fetchJson('/simulation/sequence', { method: 'POST', body: JSON.stringify(payload) }),
  uploadSimulationCsv: async (file) => {
    const formData = new FormData();
    formData.append('file', file);
    const token = localStorage.getItem('gridguard_token');
    const response = await fetch(`${API_BASE_URL}/simulation/csv-upload`, {
      method: 'POST',
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {})
      },
      body: formData
    });
    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(err.detail || err.error?.message || 'CSV Upload failed');
    }
    return response.json();
  },

  // ONI Climate Dataset (Part 4)
  getOniHistory: () => fetchJson('/environment/oni/history'),
};
