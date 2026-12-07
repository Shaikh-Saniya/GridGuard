import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const mocks = vi.hoisted(() => ({
  getTransformerModelStatus: vi.fn(),
  getMotorOverview: vi.fn(),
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
    getTransformerModelStatus: mocks.getTransformerModelStatus,
    triggerSimulateTick: mocks.triggerSimulateTick,
  },
}));

vi.mock('../../src/features/motor/services/motorApi', () => ({
  motorApi: {
    getOverview: mocks.getMotorOverview,
  },
}));

import Header from '../../src/components/layout/Header';
import WorkspaceHeader from '../../src/components/layout/WorkspaceHeader';

function renderAt(path, component) {
  return render(<MemoryRouter initialEntries={[path]}>{component}</MemoryRouter>);
}

describe('workspace-specific headers', () => {
  beforeEach(() => {
    mocks.getTransformerModelStatus.mockResolvedValue({});
    mocks.getMotorOverview.mockResolvedValue({});
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('does not expose transformer controls in the motor workspace', () => {
    renderAt('/motor/dashboard', <Header title="Motor Dashboard" />);

    expect(screen.queryByRole('combobox', { name: 'Select transformer' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Simulate Telemetry' })).toBeNull();
  });

  it('keeps transformer selection and simulation controls in the transformer workspace', () => {
    renderAt('/transformer/dashboard', <Header title="Transformer Dashboard" />);

    expect(screen.getByRole('combobox', { name: 'Select transformer' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Simulate Telemetry' })).toBeTruthy();
  });

  it('checks the API for the active workspace', async () => {
    renderAt('/motor/dashboard', <WorkspaceHeader />);

    await waitFor(() => expect(mocks.getMotorOverview).toHaveBeenCalledTimes(1));
    expect(mocks.getTransformerModelStatus).not.toHaveBeenCalled();
    expect(screen.getByText('CONNECTED')).toBeTruthy();
  });
});
