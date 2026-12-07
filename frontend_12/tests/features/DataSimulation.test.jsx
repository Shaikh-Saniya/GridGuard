import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { runScenarioSequence } = vi.hoisted(() => ({
  runScenarioSequence: vi.fn(),
}));

vi.mock('../../src/contexts/TransformerContext', () => ({
  useTransformer: () => ({ selectedTransformer: 'TX-101' }),
}));

vi.mock('../../src/services/apiClient', () => ({
  api: { runScenarioSequence },
}));

vi.mock('../../src/components/layout/Header', () => ({
  default: () => null,
}));

import DataSimulation from '../../src/features/simulation/pages/DataSimulation';

describe('Transformer simulation result', () => {
  beforeEach(() => {
    runScenarioSequence.mockReset();
    runScenarioSequence.mockResolvedValue({
      data_mode: 'SIMULATED SCENARIO (VERIFIED NORMAL)',
      observation_count: 96,
      required_count: 96,
      missing_count: 0,
      is_complete_sequence: true,
      sequence: Array.from({ length: 96 }, () => ({})),
      ml_result: {
        is_anomaly: true,
        status: 'ANOMALY DETECTED',
        reconstruction_error: 5.4713,
        threshold: 0.2432,
        threshold_ratio: 22.4967,
        health_score: 0,
        risk_category: 'CRITICAL',
        dominant_signal: 'Temperature Deviation',
        explanation: 'Backend inference flagged this sequence.',
        model_type: 'LSTM Autoencoder (model.keras)',
      },
      recommendation: {
        risk_level: 'Critical Risk',
        reasons: [],
        recommended_actions: [],
        suggested_timeframe: 'Immediate',
      },
    });
  });

  it('shows a dataset/model disagreement without overriding the backend classification', async () => {
    render(<DataSimulation />);
    fireEvent.click(screen.getByRole('button', { name: /Verified Normal \(Dataset\)/ }));

    expect(await screen.findByText('Dataset and model result disagree')).toBeInTheDocument();
    expect(screen.getByText('ANOMALY DETECTED')).toBeInTheDocument();
    expect(screen.getByText(/backend model classified it as anomalous/i)).toBeInTheDocument();
  });
});
