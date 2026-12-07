import type {
  PlaybackSpeed,
  ReplayState,
  ScenarioMeta,
  SystemConfigPayload,
} from '../types/monitoring';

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
      msg = err.detail || err.message || msg;
    } catch {
      // ignore json parse failure
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getHealth: () => requestJson<Record<string, unknown>>('/health'),
  getOverview: () => requestJson<Record<string, any>>('/overview'),
  getLiveMonitoring: () => requestJson<{ replay: ReplayState; frozen_threshold: number }>('/monitoring/live'),

  listScenarios: () =>
    requestJson<{ total: number; prepared_count: number; generated_count: number; scenarios: ScenarioMeta[] }>('/scenarios'),
  getScenarioDetail: (caseId: string) =>
    requestJson<{ scenario: ScenarioMeta; validation: Record<string, any>; preview: Record<string, any>[] }>(`/scenarios/${encodeURIComponent(caseId)}`),
  generateCustomSimulation: (payload: Record<string, unknown>) =>
    requestJson<{ scenario: ScenarioMeta; observations: Record<string, any>[] }>('/scenarios/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getReplayStatus: (includeHistory = true) =>
    requestJson<ReplayState>(`/replay/status?include_history=${includeHistory}`),
  startReplay: (caseId: string, speed: PlaybackSpeed) =>
    requestJson<ReplayState>('/replay/start', {
      method: 'POST',
      body: JSON.stringify({ case_id: caseId, speed }),
    }),
  pauseReplay: () => requestJson<ReplayState>('/replay/pause', { method: 'POST' }),
  resumeReplay: () => requestJson<ReplayState>('/replay/resume', { method: 'POST' }),
  stopReplay: () => requestJson<ReplayState>('/replay/stop', { method: 'POST' }),
  resetReplay: (caseId?: string) =>
    requestJson<ReplayState>(
      `/replay/reset${caseId ? `?case_id=${encodeURIComponent(caseId)}` : ''}`,
      { method: 'POST' }
    ),
  setReplaySpeed: (speed: PlaybackSpeed) =>
    requestJson<ReplayState>('/replay/speed', {
      method: 'POST',
      body: JSON.stringify({ speed }),
    }),

  getLayer1Rules: (sessionId?: string) =>
    requestJson<Record<string, any>>(
      `/layer1/rules${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ''}`
    ),
  getLayer2Anomaly: (sessionId?: string) =>
    requestJson<Record<string, any>>(
      `/layer2/anomaly${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ''}`
    ),
  getLayer3Alerts: (params?: { source?: string; severity?: string; session_id?: string }) => {
    const q = new URLSearchParams();
    if (params?.source) q.set('source', params.source);
    if (params?.severity) q.set('severity', params.severity);
    if (params?.session_id) q.set('session_id', params.session_id);
    const qs = q.toString();
    return requestJson<Record<string, any>>(`/layer3/alerts${qs ? `?${qs}` : ''}`);
  },

  getSessions: () => requestJson<{ sessions: Record<string, any>[] }>('/sessions'),
  getSessionDetails: (sessionId: string) =>
    requestJson<Record<string, any>>(`/sessions/${encodeURIComponent(sessionId)}`),

  getEvaluationReports: () => requestJson<Record<string, any>>('/reports/evaluation'),
  regenerateReports: () => requestJson<Record<string, any>>('/reports/regenerate', { method: 'POST' }),
  getReportDownloadUrl: (name: string) => `${API_BASE}/reports/download/${encodeURIComponent(name)}`,
  getSessionDownloadUrl: (sessionId: string) =>
    `${API_BASE}/reports/session/${encodeURIComponent(sessionId)}/download`,

  getConfig: () => requestJson<SystemConfigPayload>('/config'),
  updateConfig: (payload: Record<string, unknown>) =>
    requestJson<SystemConfigPayload>('/config', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
};

export function createReplayWebSocketUrl(): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/ws/replay`;
}
