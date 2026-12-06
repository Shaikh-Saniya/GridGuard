import type {
  MotorAlertRecord,
  MotorDeviceStatus,
  MotorFeatureRecord,
  MotorHealthRecord,
  MotorOverviewData,
  MotorProtectiveTripRecord,
  MotorReadingRecord,
  MotorRuleStatusRecord,
  MotorRunRecord,
  MotorRuntimeStateRecord,
  MotorSimulationScenarioMeta,
  MotorSource,
  MotorStateTransitionRecord,
} from '../types/motor';

const API_BASE = '/api/v1';

async function requestJson<T>(path: string, options?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  });
  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    try {
      const err = await resp.json();
      msg = typeof err.detail === 'string' ? err.detail : err.detail?.detail || err.message || msg;
    } catch {
      // ignore json parse failure
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const motorApi = {
  getUnifiedOverview: (motorId = 'motor-A', motorSource: MotorSource = 'LIVE') =>
    requestJson<Record<string, any>>(
      `/unified/overview?motor_id=${encodeURIComponent(motorId)}&motor_source=${encodeURIComponent(motorSource)}`
    ),

  getOverview: (motorId = 'motor-A', source: MotorSource = 'LIVE') =>
    requestJson<MotorOverviewData>(
      `/motor/overview?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`
    ),

  getConfig: () => requestJson<Record<string, any>>('/motor/config'),

  getBaselines: (motorId = 'motor-A', source: MotorSource = 'LIVE') =>
    requestJson<{ motor_id: string; source: string; min_samples_required: number; baselines: any[] }>(
      `/motor/baselines?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`
    ),

  getLatest: (motorId = 'motor-A', source: MotorSource = 'LIVE') =>
    requestJson<{ reading: MotorReadingRecord | null; feature: MotorFeatureRecord | null }>(
      `/motor/readings/latest?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`
    ),

  getReadingHistory: (motorId = 'motor-A', source: MotorSource = 'LIVE', limit = 120) =>
    requestJson<Array<{ reading: MotorReadingRecord; feature: MotorFeatureRecord | null }>>(
      `/motor/readings?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}&limit=${limit}`
    ),

  getHealth: (motorId = 'motor-A', source: MotorSource = 'LIVE') =>
    requestJson<{ latest: MotorHealthRecord | null; history: MotorHealthRecord[] }>(
      `/motor/health?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`
    ),

  getDataQuality: (motorId = 'motor-A', source: MotorSource = 'LIVE') =>
    requestJson<{ score: number; valid_sensors: number; total_sensors: number }>(
      `/motor/dq?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`
    ),

  getRulesStatus: (motorId = 'motor-A', source: MotorSource = 'LIVE') =>
    requestJson<MotorRuleStatusRecord[]>(
      `/motor/rules/status?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`
    ),

  getRuleEvents: (motorId = 'motor-A', source: MotorSource = 'LIVE', limit = 100, ruleId?: string) => {
    const q = new URLSearchParams({ motor_id: motorId, source, limit: String(limit) });
    if (ruleId) q.set('rule_id', ruleId);
    return requestJson<MotorRuleStatusRecord[]>(`/motor/events?${q.toString()}`);
  },

  getState: (motorId = 'motor-A', source: MotorSource = 'LIVE') =>
    requestJson<{
      runtime: MotorRuntimeStateRecord | null;
      transitions: MotorStateTransitionRecord[];
      protective_trips: MotorProtectiveTripRecord[];
    }>(`/motor/state?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`),

  resetProtection: (motorId = 'motor-A', source: MotorSource = 'LIVE', force = false) =>
    requestJson<{ reset: boolean }>(
      `/motor/state/reset?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}&force=${force}`,
      { method: 'POST' }
    ),

  acknowledgeTrip: (tripId: string) =>
    requestJson<MotorProtectiveTripRecord>(`/motor/state/trips/${encodeURIComponent(tripId)}/ack`, {
      method: 'POST',
    }),

  getAlerts: (params: {
    motor_id?: string;
    source?: MotorSource;
    status?: string;
    severity?: string;
    limit?: number;
  }) => {
    const q = new URLSearchParams();
    if (params.motor_id) q.set('motor_id', params.motor_id);
    if (params.source) q.set('source', params.source);
    if (params.status) q.set('status', params.status);
    if (params.severity) q.set('severity', params.severity);
    q.set('limit', String(params.limit ?? 50));
    return requestJson<MotorAlertRecord[]>(`/motor/alerts?${q.toString()}`);
  },

  getAlertDetail: (alertId: string) =>
    requestJson<MotorAlertRecord>(`/motor/alerts/${encodeURIComponent(alertId)}`),

  acknowledgeAlert: (alertId: string) =>
    requestJson<MotorAlertRecord>(`/motor/alerts/${encodeURIComponent(alertId)}/ack`, {
      method: 'POST',
    }),

  // Simulation (6 documented scenarios)
  listSimulationScenarios: () =>
    requestJson<MotorSimulationScenarioMeta[]>('/motor/simulation/scenarios'),

  startSimulation: (payload: {
    scenario: string;
    motor_id: string;
    duration_s: number;
    speed_multiplier: number;
    params?: Record<string, number>;
  }) =>
    requestJson<{ sim_run_id: string; scenario: string; source: string; synthetic: boolean }>(
      '/motor/simulation/start',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  pauseSimulation: (simRunId: string) =>
    requestJson<Record<string, any>>('/motor/simulation/pause', {
      method: 'POST',
      body: JSON.stringify({ sim_run_id: simRunId }),
    }),

  resumeSimulation: (simRunId: string) =>
    requestJson<Record<string, any>>('/motor/simulation/resume', {
      method: 'POST',
      body: JSON.stringify({ sim_run_id: simRunId }),
    }),

  setSimulationSpeed: (simRunId: string, speedMultiplier: number) =>
    requestJson<Record<string, any>>('/motor/simulation/speed', {
      method: 'POST',
      body: JSON.stringify({ sim_run_id: simRunId, speed_multiplier: speedMultiplier }),
    }),

  stopSimulation: (simRunId: string) =>
    requestJson<Record<string, any>>('/motor/simulation/stop', {
      method: 'POST',
      body: JSON.stringify({ sim_run_id: simRunId }),
    }),

  resetSimulation: (motorId = 'motor-A') =>
    requestJson<Record<string, any>>(`/motor/simulation/reset?motor_id=${encodeURIComponent(motorId)}`, {
      method: 'POST',
    }),

  getActiveSimulations: (motorId = 'motor-A') =>
    requestJson<Array<Record<string, any>>>(`/motor/simulation/active?motor_id=${encodeURIComponent(motorId)}`),

  // Dummy scenarios (fault injection)
  startDummyScenario: (payload: { motor_id: string; scenario: string; duration_s?: number; speed_multiplier: number }) =>
    requestJson<Record<string, any>>('/motor/scenario/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  stopDummyScenario: (runId: string) =>
    requestJson<Record<string, any>>('/motor/scenario/stop', {
      method: 'POST',
      body: JSON.stringify({ run_id: runId }),
    }),

  // Runs, Replay & CSV
  listRuns: (motorId = 'motor-A', source?: MotorSource, limit = 30) => {
    const q = new URLSearchParams({ motor_id: motorId, limit: String(limit) });
    if (source) q.set('source', source);
    return requestJson<MotorRunRecord[]>(`/motor/runs?${q.toString()}`);
  },

  startReplay: (runId: string, speedMultiplier = 1.0) =>
    requestJson<Record<string, any>>(`/motor/runs/${encodeURIComponent(runId)}/replay`, {
      method: 'POST',
      body: JSON.stringify({ speed_multiplier: speedMultiplier, target_source: 'REPLAY', sync: false }),
    }),

  pauseReplay: (replayRunId: string) =>
    requestJson<Record<string, any>>('/motor/replay/pause', {
      method: 'POST',
      body: JSON.stringify({ replay_run_id: replayRunId }),
    }),

  resumeReplay: (replayRunId: string) =>
    requestJson<Record<string, any>>('/motor/replay/resume', {
      method: 'POST',
      body: JSON.stringify({ replay_run_id: replayRunId }),
    }),

  stopReplay: (replayRunId: string) =>
    requestJson<Record<string, any>>('/motor/replay/stop', {
      method: 'POST',
      body: JSON.stringify({ replay_run_id: replayRunId }),
    }),

  setReplaySpeed: (replayRunId: string, speedMultiplier: number) =>
    requestJson<Record<string, any>>('/motor/replay/speed', {
      method: 'POST',
      body: JSON.stringify({ replay_run_id: replayRunId, speed_multiplier: speedMultiplier }),
    }),

  resetReplay: (motorId = 'motor-A') =>
    requestJson<Record<string, any>>(`/motor/replay/reset?motor_id=${encodeURIComponent(motorId)}`, {
      method: 'POST',
    }),

  getReplayStatus: (motorId = 'motor-A') =>
    requestJson<{ replays: Array<Record<string, any>> }>(
      `/motor/replay/status?motor_id=${encodeURIComponent(motorId)}`
    ),

  importCsv: async (file: File): Promise<{ run_id: string; motor_id: string; imported: number; errors: any[] }> => {
    const form = new FormData();
    form.append('file', file);
    const resp = await fetch(`${API_BASE}/motor/runs/import`, { method: 'POST', body: form });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}));
      throw new Error(body.detail || `CSV import failed (${resp.status})`);
    }
    return resp.json();
  },

  getExportCsvUrl: (runId: string) => `${API_BASE}/motor/runs/${encodeURIComponent(runId)}/export.csv`,

  // IoT Devices
  listDevices: (motorId?: string) =>
    requestJson<MotorDeviceStatus[]>(
      `/motor/devices${motorId ? `?motor_id=${encodeURIComponent(motorId)}` : ''}`
    ),

  registerDevice: (payload: {
    device_id: string;
    motor_id: string;
    name: string;
    firmware_version?: string;
    hardware_profile: string;
    api_key?: string;
    heartbeat_timeout_s: number;
  }) =>
    requestJson<MotorDeviceStatus>('/motor/devices/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

export function createMotorWebSocketUrl(motorId: string, source: MotorSource): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/ws/motor?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`;
}
