import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const mocks = vi.hoisted(() => ({
  getTransformerOverview: vi.fn(),
  getTransformerAssets: vi.fn(),
  getTransformerModelStatus: vi.fn(),
  triggerSimulateTick: vi.fn(),
}));

vi.mock('../../src/contexts/TransformerContext', () => ({
  useTransformer: () => ({
    selectedTransformer: 'TX-101',
    setSelectedTransformer: vi.fn(),
    transformers: [{ id: 'tx-101', transformer_code: 'TX-101', name: 'Main Substation' }],
  }),
}));

vi.mock('../../src/services/apiClient', () => ({
  api: {
    getTransformerOverview: mocks.getTransformerOverview,
    getTransformerAssets: mocks.getTransformerAssets,
    getTransformerModelStatus: mocks.getTransformerModelStatus,
    triggerSimulateTick: mocks.triggerSimulateTick,
  },
}));

import Dashboard from '../../src/features/dashboard/pages/Dashboard';

describe('Transformer dashboard API data', () => {
  beforeEach(() => {
    mocks.getTransformerOverview.mockResolvedValue({
      asset_count: 1,
      active_incident_count: 0,
      source: 'PERSISTED_BACKEND_DATA',
      assets: [{
        asset_id: 'TX-101',
        name: 'Transformer TX-101',
        location: 'Main Substation Bay 1',
        status: 'Healthy',
        latest_reading: {
          timestamp: '2026-02-01T00:00:00Z',
          temperature: 70.1,
          ambient_temperature: 32.8,
          humidity: 54.0,
          vibration: 2.22,
          current: 156.9,
          voltage: 231.6,
          load: 156.9,
          power_factor: 0.95,
          source: 'LIVE_TELEMETRY',
        },
        active_incidents: [],
      }],
    });
    mocks.getTransformerAssets.mockResolvedValue({
      assets: [{ asset_id: 'TX-101', status: 'Healthy' }],
    });
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('uses the overview telemetry for both the selected asset and asset list', async () => {
    render(
      <MemoryRouter initialEntries={['/transformer/dashboard']}>
        <Dashboard />
      </MemoryRouter>
    );

    expect(await screen.findByText('70.1 °C')).toBeTruthy();
    expect(screen.getByText('54.0 %')).toBeTruthy();
    expect(screen.getByText('231.6 V')).toBeTruthy();
    expect(screen.getByText('0.95')).toBeTruthy();
    expect(screen.getByText('Telemetry present')).toBeTruthy();
    expect(screen.getByText(/Source: LIVE_TELEMETRY/)).toBeTruthy();
    expect(screen.queryByText('No telemetry')).toBeNull();
    expect(screen.getAllByRole('combobox', { name: 'Select transformer' })).toHaveLength(1);
    expect(mocks.getTransformerOverview).toHaveBeenCalledTimes(1);
    expect(mocks.getTransformerAssets).not.toHaveBeenCalled();
  });
});
