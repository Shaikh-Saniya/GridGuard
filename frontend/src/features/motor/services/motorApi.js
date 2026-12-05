const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1';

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
  getSimulationScenarios: () => motorFetch('/motor/simulation/scenarios'),
  getActiveSimulations: () => motorFetch('/motor/simulation/active'),
  startSimulation: (payload) => motorFetch('/motor/simulation/start', { method: 'POST', body: JSON.stringify(payload) }),
  stopSimulation: (simRunId) => motorFetch('/motor/simulation/stop', { method: 'POST', body: JSON.stringify({ sim_run_id: simRunId }) }),
  getConfig: () => motorFetch('/motor/config'),
  getHealth: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/health?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getDataQuality: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/dq?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getLatest: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/readings/latest?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getRules: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/rules/status?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getState: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/state?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),
  getRuns: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/runs?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}&limit=20`),
  getAlerts: (motorId = 'motor-A', source = 'LIVE', status) =>
    motorFetch(`/motor/alerts?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}${status ? `&status=${status}` : ''}&limit=20`),
  startScenario: (payload) => motorFetch('/motor/scenario/start', { method: 'POST', body: JSON.stringify(payload) }),
  stopScenario: (runId) => motorFetch('/motor/scenario/stop', { method: 'POST', body: JSON.stringify({ run_id: runId }) }),
  replayRun: (runId, speedMultiplier) =>
    motorFetch(`/motor/runs/${encodeURIComponent(runId)}/replay`, {
      method: 'POST',
      body: JSON.stringify({ speed_multiplier: speedMultiplier, target_source: 'REPLAY' }),
    }),
  resetProtection: (motorId = 'motor-A', source = 'LIVE') =>
    motorFetch(`/motor/state/reset?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`, { method: 'POST' }),
};
