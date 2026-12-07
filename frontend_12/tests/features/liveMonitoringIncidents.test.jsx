import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';

const mocks = vi.hoisted(() => ({
  getDashboardSummary: vi.fn(),
  getTelemetryHistory: vi.fn(),
  getTransformerIncidents: vi.fn(),
  getTransformerIncident: vi.fn(),
  websocketCallback: null,
}));

vi.mock('../../src/components/layout/Header', () => ({ default: () => null }));
vi.mock('../../src/components/charts/SensorLineChart', () => ({ default: () => null }));
vi.mock('../../src/components/visualization/Transformer3DView', () => ({ default: () => null }));
vi.mock('../../src/contexts/TransformerContext', () => ({
  useTransformer: () => ({ selectedTransformer: 'TX-101' }),
}));
vi.mock('../../src/services/apiClient', () => ({
  api: {
    getDashboardSummary: mocks.getDashboardSummary,
    getTelemetryHistory: mocks.getTelemetryHistory,
    getTransformerIncidents: mocks.getTransformerIncidents,
    getTransformerIncident: mocks.getTransformerIncident,
  },
}));
vi.mock('../../src/services/websocketClient', () => ({
  TelemetryWebSocket: class {
    constructor(_transformerId, callback) {
      mocks.websocketCallback = callback;
    }

    connect() {}

    disconnect() {}
  },
}));

import LiveMonitoring from '../../src/features/telemetry/pages/LiveMonitoring';

const initialIncident = {
  incident_id: 'incident-123',
  device_id: 'TX-101',
  status: 'ACTIVE',
  current_severity: 'CRITICAL',
  last_updated: '2026-12-08T01:30:00',
  data_quality_status: 'NORMAL',
  source_events: [{
    source_layer: 'LAYER1',
    source_event_id: 'source-123',
    source_status: 'ACTIVE',
    source_timestamp: '2026-12-08T01:30:00',
    snapshot: { ati: 42, rule_id: 'L1_ATI_HIGH' },
  }],
};

describe('Live Monitoring incident delivery', () => {
  beforeEach(() => {
    mocks.getDashboardSummary.mockResolvedValue({
      temperature: 40,
      vibration: 1,
      load_current: 80,
      voltage: 240,
      humidity: 45,
      status: 'Healthy',
      last_updated: '2026-12-08T01:30:00',
    });
    mocks.getTelemetryHistory.mockResolvedValue([]);
    mocks.getTransformerIncidents.mockResolvedValue({
      active_incidents: [initialIncident],
      recent_incidents: [initialIncident],
    });
    mocks.getTransformerIncident.mockResolvedValue(initialIncident);
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('loads persisted incident data and applies WebSocket updates without stale overwrites', async () => {
    render(<LiveMonitoring />);

    const incidentId = await screen.findByTestId('incident-id');
    expect(incidentId.textContent).toBe('incident-123');
    expect(screen.getByText('ACTIVE · CRITICAL')).toBeTruthy();
    expect(screen.getByText(/LAYER1 · ACTIVE · 2026-12-08T01:30:00/)).toBeTruthy();
    expect(screen.getByTestId('incident-snapshot').textContent).toContain('"ati": 42');

    const updatedIncident = {
      ...initialIncident,
      status: 'RECOVERING',
      current_severity: 'WARNING',
      last_updated: '2026-12-08T01:45:00',
      source_events: [{
        ...initialIncident.source_events[0],
        source_timestamp: '2026-12-08T01:45:00',
        snapshot: { ati: 35, rule_id: 'L1_ATI_HIGH' },
      }],
    };
    mocks.websocketCallback({ event: 'incident.updated', incident: updatedIncident });

    await waitFor(() => {
      expect(screen.getByText('RECOVERING · WARNING')).toBeTruthy();
      expect(screen.getByTestId('incident-updated').textContent).toBe('2026-12-08T01:45:00');
    });
    expect(screen.getByTestId('incident-snapshot').textContent).toContain('"ati": 35');

    mocks.websocketCallback({
      event: 'incident.updated',
      incident: { ...initialIncident, last_updated: '2026-12-08T01:30:00' },
    });
    expect(screen.getByText('RECOVERING · WARNING')).toBeTruthy();
  });
});
