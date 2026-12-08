const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

export async function apiFetch(path, options = {}) {
  const token = localStorage.getItem('gridguard_token');
  const headers = {
    ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  const url = path.startsWith('http') || path === '/health' ? path : `${API_BASE}${path}`;
  const res = await fetch(url, { ...options, headers });

  if (!res.ok) {
    let msg = `HTTP ${res.status} ${res.statusText}`;
    try {
      const err = await res.json();
      msg = err.detail || err.error?.message || err.message || msg;
    } catch {
      // Non-JSON error body
    }
    throw new Error(msg);
  }

  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    return res.json();
  }
  return res;
}

export const api = {
  // System & Auth
  health: () => apiFetch('/health'),
  login: (username, password) =>
    apiFetch('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) }),
  register: (payload) =>
    apiFetch('/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  me: () => apiFetch('/auth/me'),

  // Transformer Operations & Overview
  getTransformers: () => apiFetch('/transformers'),
  getTransformerOverview: (id) => apiFetch(`/transformer/overview?transformer_id=${encodeURIComponent(id)}`),
  getDashboardSummary: (id, range = '7 Days') =>
    apiFetch(`/dashboard/summary?range=${encodeURIComponent(range)}&transformer_id=${encodeURIComponent(id)}`),
  getTelemetry: (id, limit = 100) =>
    apiFetch(`/transformers/${encodeURIComponent(id)}/telemetry?limit=${limit}`),

  // Thermal Stress & El Niño
  getThermalStress: (id, range = '7 Days') =>
    apiFetch(`/thermal-stress?range=${encodeURIComponent(range)}&transformer_id=${encodeURIComponent(id)}`),
  getEnvSummary: () => apiFetch('/environment/summary'),
  getEnvOniHistory: () => apiFetch('/environment/oni/history'),

  // AI Anomaly & 3-Layer Analysis
  getAnomaly: (id) => apiFetch(`/anomaly?transformer_id=${encodeURIComponent(id)}`),
  getModelStatus: (id) => apiFetch(`/transformer/model/status?transformer_id=${encodeURIComponent(id)}`),
  getLayer2History: (id, limit = 96) =>
    apiFetch(`/transformer/layer2/history?transformer_id=${encodeURIComponent(id)}&limit=${limit}`),
  getRulesStatus: () => apiFetch('/transformer/rules/status'),
  getIncidents: () => apiFetch('/transformer/incidents'),

  // Maintenance, Alerts & Reports
  getMaintenance: (id) => apiFetch(`/maintenance?transformer_id=${encodeURIComponent(id)}`),
  getAlerts: (id, limit = 50) =>
    apiFetch(`/alerts?transformer_id=${encodeURIComponent(id)}&limit=${limit}`),
  acknowledgeAlert: (alertId) =>
    apiFetch(`/alerts/${encodeURIComponent(alertId)}/acknowledge`, { method: 'PATCH' }),
  getReports: () => apiFetch('/reports'),

  // Transformer Replay
  getReplayCases: () => apiFetch('/replay/cases'),
  startReplay: (case_id, device_id = 'T1', speed = '1x') =>
    apiFetch('/replay/start', { method: 'POST', body: JSON.stringify({ case_id, device_id, speed }) }),
  pauseReplay: (runId) => apiFetch(`/replay/${runId}/pause`, { method: 'POST' }),
  resumeReplay: (runId) => apiFetch(`/replay/${runId}/resume`, { method: 'POST' }),
  stepReplay: (runId) => apiFetch(`/replay/${runId}/step`, { method: 'POST' }),
  stopReplay: (runId) => apiFetch(`/replay/${runId}/stop`, { method: 'POST' }),
  resetReplay: (runId) => apiFetch(`/replay/${runId}/reset`, { method: 'POST' }),
  setReplaySpeed: (runId, speed) =>
    apiFetch(`/replay/${runId}/speed`, { method: 'POST', body: JSON.stringify({ speed }) }),
  getReplayStatus: (runId) => apiFetch(`/replay/${runId}/status`),
  getReplayEvents: (runId, afterSeq = 0) =>
    apiFetch(`/replay/${runId}/events?after_seq=${afterSeq}`),

  // Motor Subsystem
  getMotorOverview: (motorId = 'motor-A', source = 'LIVE') =>
    apiFetch(`/motor/overview?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getMotorLatestReading: (motorId = 'motor-A', source = 'LIVE') =>
    apiFetch(`/motor/readings/latest?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getMotorHealth: (motorId = 'motor-A', source = 'LIVE') =>
    apiFetch(`/motor/health?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getMotorRules: (motorId = 'motor-A', source = 'LIVE') =>
    apiFetch(`/motor/rules/status?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getMotorState: (motorId = 'motor-A', source = 'LIVE') =>
    apiFetch(`/motor/state?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getMotorAlerts: (motorId = 'motor-A', source = 'LIVE') =>
    apiFetch(`/motor/alerts?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}&limit=20`),
  startMotorSim: (payload) =>
    apiFetch('/motor/simulation/start', { method: 'POST', body: JSON.stringify(payload) }),
  stopMotorSim: (sim_run_id) =>
    apiFetch('/motor/simulation/stop', { method: 'POST', body: JSON.stringify({ sim_run_id }) }),
  getMotorRuns: (motorId = 'motor-A', source = '') =>
    apiFetch(`/motor/runs?motor_id=${encodeURIComponent(motorId)}${source ? `&source=${encodeURIComponent(source)}` : ''}&limit=50`),
  startMotorReplay: (runId, speed_multiplier = 1.0) =>
    apiFetch(`/motor/runs/${encodeURIComponent(runId)}/replay`, {
      method: 'POST',
      body: JSON.stringify({ speed_multiplier, target_source: 'REPLAY', sync: false }),
    }),
};
