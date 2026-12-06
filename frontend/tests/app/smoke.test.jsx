import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';

import App from '../../src/app/App';
import AppRouter from '../../src/app/router';
import Providers from '../../src/app/providers';
import { api } from '../../src/services/apiClient';
import { TelemetryWebSocket } from '../../src/services/websocketClient';
import { motorApi } from '../../src/features/motor/services/motorApi';
import { SampleDataProvider, useSampleData } from '../../src/contexts/SampleDataContext';

function SampleModeLabel() {
  const { sampleMode } = useSampleData();
  return <span>{sampleMode ? 'Sample data' : 'Live API'}</span>;
}

describe('application assembly', () => {
  it('exports the root app, router and providers', () => {
    expect(typeof App).toBe('function');
    expect(typeof AppRouter).toBe('function');
    expect(typeof Providers).toBe('function');
  });

  it('starts in live API mode instead of fixture mode', () => {
    render(
      <SampleDataProvider>
        <SampleModeLabel />
      </SampleDataProvider>
    );
    expect(screen.getByText('Live API')).toBeTruthy();
  });

  it('keeps the shared API client contract', () => {
    expect(typeof api.getDashboardSummary).toBe('function');
    expect(typeof api.getAlerts).toBe('function');
    expect(typeof api.login).toBe('function');
    expect(typeof TelemetryWebSocket).toBe('function');
  });

  it('keeps the motor API client contract', () => {
    expect(typeof motorApi.getLatest).toBe('function');
    expect(typeof motorApi.getHealth).toBe('function');
    expect(typeof motorApi.getRules).toBe('function');
  });

  it('keeps the transformer API contract', () => {
    expect(typeof api.getTransformerHealth).toBe('function');
    expect(typeof api.getTransformerRules).toBe('function');
    expect(typeof api.getTransformerModelStatus).toBe('function');
    expect(typeof api.startTransformerDemo).toBe('function');
  });
});
