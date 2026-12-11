const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '');

async function motorFetch(path, options = {}) {
  const token = localStorage.getItem('gridguard_token');
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Motor API error: ${response.status}`);
  }
  return response.json();
}

export const motorApi = {
  getOverview: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/overview?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getConfig: () => motorFetch('/motor/config'),
  getDevices: () => motorFetch('/motor/devices'),
  getEvents: (motorId = 'motor-A', source = 'LIVE', limit = 100) =>
    motorFetch(`/motor/events?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}&limit=${limit}`),
  getHealth: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/health?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getDataQuality: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/dq?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getLatest: async (motorId = 'motor-A', source = 'LIVE') => {
    const response = await motorFetch(`/motor/readings/latest?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`);
    return { ...response, http_received_at: performance.now() };
  },
  getReadings: (motorId = 'motor-A', source = 'LIVE', limit = 100) =>
    motorFetch(`/motor/readings?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}&limit=${limit}`),
  getRules: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/rules/status?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getState: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/state?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getRuns: (motorId = null, source = null) => {
    const params = new URLSearchParams({ limit: '100' });
    if (motorId) params.set('motor_id', motorId);
    if (source) params.set('source', source);
    return motorFetch(`/motor/runs?${params.toString()}`);
  },
  getRun: (runId) => motorFetch(`/motor/runs/${encodeURIComponent(runId)}`),
  getRunReadings: (runId, limit = 1000) =>
    motorFetch(`/motor/runs/${encodeURIComponent(runId)}/readings?limit=${limit}`),
  getAlerts: (motorId = 'motor-A', source = 'LIVE', status) =>
    motorFetch(`/motor/alerts?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}${status ? `&status=${status}` : ''}&limit=20`),
  getSimulationScenarios: () => motorFetch('/motor/simulation/scenarios'),
  getActiveSimulations: () => motorFetch('/motor/simulation/active'),
  startSimulation: (payload) => motorFetch('/motor/simulation/start', {
    method: 'POST',
    body: JSON.stringify({ duration_s: 180, ...payload }),
  }),
  stopSimulation: (simRunId) => motorFetch('/motor/simulation/stop', {
    method: 'POST',
    body: JSON.stringify({ sim_run_id: simRunId }),
  }),
  startScenario: (payload) => motorFetch('/motor/scenario/start', {
    method: 'POST',
    body: JSON.stringify(payload),
  }),
  stopScenario: (runId) => motorFetch('/motor/scenario/stop', {
    method: 'POST',
    body: JSON.stringify({ run_id: runId }),
  }),
  replayRun: (runId, speedMultiplier = 1.0, sync = false) =>
    motorFetch(`/motor/runs/${encodeURIComponent(runId)}/replay`, {
      method: 'POST',
      body: JSON.stringify({ speed_multiplier: speedMultiplier, target_source: 'REPLAY', sync }),
    }),
  pauseReplay: (replayRunId) => motorFetch('/motor/replay/pause', { method: 'POST', body: JSON.stringify({ replay_run_id: replayRunId }) }),
  resumeReplay: (replayRunId) => motorFetch('/motor/replay/resume', { method: 'POST', body: JSON.stringify({ replay_run_id: replayRunId }) }),
  stopReplay: (replayRunId) => motorFetch('/motor/replay/stop', { method: 'POST', body: JSON.stringify({ replay_run_id: replayRunId }) }),
  setReplaySpeed: (replayRunId, speedMultiplier) =>
    motorFetch('/motor/replay/speed', { method: 'POST', body: JSON.stringify({ replay_run_id: replayRunId, speed_multiplier: speedMultiplier }) }),
  resetReplay: (motorId = 'motor-A') =>
    motorFetch(`/motor/replay/reset?motor_id=${encodeURIComponent(motorId)}`, { method: 'POST' }),
  getReplayStatus: (motorId = null) =>
    motorFetch(`/motor/replay/status${motorId ? `?motor_id=${encodeURIComponent(motorId)}` : ''}`),
  getLiveStatus: (motorId = 'motor-A') =>
    motorFetch(`/motor/live/status?motor_id=${encodeURIComponent(motorId)}`),
  resetProtection: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/state/reset?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`, { method: 'POST' }),
};
