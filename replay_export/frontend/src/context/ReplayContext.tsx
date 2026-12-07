import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { api, createReplayWebSocketUrl } from '../services/api';
import type {
  Layer2ScoreRecord,
  ObservationRecord,
  PlaybackSpeed,
  ReplayState,
  ScenarioMeta,
} from '../types/monitoring';

interface ReplayContextValue {
  replay: ReplayState;
  observations: ObservationRecord[];
  layer2Scores: Layer2ScoreRecord[];
  scenarios: ScenarioMeta[];
  wsConnected: boolean;
  loadingScenarios: boolean;
  actionError: string | null;
  clearError: () => void;
  refreshScenarios: () => Promise<void>;
  refreshReplayState: () => Promise<void>;
  startReplay: (caseId: string, speed: PlaybackSpeed) => Promise<void>;
  pauseReplay: () => Promise<void>;
  resumeReplay: () => Promise<void>;
  stopReplay: () => Promise<void>;
  resetReplay: (caseId?: string) => Promise<void>;
  changeSpeed: (speed: PlaybackSpeed) => Promise<void>;
}

const DEFAULT_REPLAY_STATE: ReplayState = {
  session_id: null,
  case_id: null,
  scenario_name: null,
  source_type: null,
  data_label: 'SIMULATED',
  status: 'idle',
  speed: '5x',
  total_observations: 0,
  processed_observations: 0,
  valid_observations: 0,
  required_observations: 96,
  progress_pct: 0,
  current_timestamp: null,
  model_ready: false,
  ai_readiness_message: 'Collecting valid history: 0/96',
  latest_observation: null,
  latest_layer1: null,
  latest_layer2: null,
  latest_layer3: null,
  counts: {
    layer1_events: 0,
    layer1_active: 0,
    layer2_windows: 0,
    layer2_anomalies: 0,
    layer3_alerts: 0,
    layer3_rule_only: 0,
    layer3_ai_only: 0,
    layer3_combined: 0,
  },
  layer1_events: [],
  layer3_alerts: [],
  summary: null,
  error_message: null,
};

const ReplayContext = createContext<ReplayContextValue | null>(null);

export const ReplayProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [replay, setReplay] = useState<ReplayState>(DEFAULT_REPLAY_STATE);
  const [observations, setObservations] = useState<ObservationRecord[]>([]);
  const [layer2Scores, setLayer2Scores] = useState<Layer2ScoreRecord[]>([]);
  const [scenarios, setScenarios] = useState<ScenarioMeta[]>([]);
  const [wsConnected, setWsConnected] = useState(false);
  const [loadingScenarios, setLoadingScenarios] = useState(true);
  const [actionError, setActionError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<number | null>(null);

  const refreshScenarios = useCallback(async () => {
    setLoadingScenarios(true);
    try {
      const res = await api.listScenarios();
      setScenarios(res.scenarios);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to load scenarios');
    } finally {
      setLoadingScenarios(false);
    }
  }, []);

  const applyFullState = useCallback((state: ReplayState) => {
    setReplay(state);
    if (Array.isArray(state.observations_history)) {
      setObservations(state.observations_history);
    }
    if (Array.isArray(state.layer2_scores)) {
      setLayer2Scores(state.layer2_scores);
    }
  }, []);

  const refreshReplayState = useCallback(async () => {
    try {
      const state = await api.getReplayStatus(true);
      applyFullState(state);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to fetch replay state');
    }
  }, [applyFullState]);

  useEffect(() => {
    void refreshScenarios();
    void refreshReplayState();
  }, [refreshScenarios, refreshReplayState]);

  useEffect(() => {
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      const ws = new WebSocket(createReplayWebSocketUrl());
      wsRef.current = ws;

      ws.onopen = () => {
        if (!unmounted) setWsConnected(true);
      };

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'replay_snapshot' || msg.type === 'replay_started' || msg.type === 'replay_reset') {
            if (msg.state) {
              applyFullState(msg.state);
              if (msg.type === 'replay_started' || msg.type === 'replay_reset') {
                setObservations(msg.state.observations_history || []);
                setLayer2Scores(msg.state.layer2_scores || []);
              }
            }
          } else if (msg.type === 'replay_tick') {
            if (msg.state) setReplay(msg.state);
            if (msg.observation) {
              setObservations((prev) => {
                if (prev.length > 0 && prev[prev.length - 1].step_index === msg.observation.step_index) {
                  return prev;
                }
                return [...prev, msg.observation];
              });
            }
            if (msg.layer2_score) {
              setLayer2Scores((prev) => {
                if (prev.length > 0 && prev[prev.length - 1].window_end === msg.layer2_score.window_end) {
                  return prev;
                }
                return [...prev, msg.layer2_score];
              });
            }
          } else if (msg.type === 'replay_status' || msg.type === 'replay_completed' || msg.type === 'replay_error') {
            if (msg.state) setReplay(msg.state);
            if (msg.type === 'replay_error' && msg.error) {
              setActionError(msg.error);
            }
          }
        } catch {
          // ignore malformed ws message
        }
      };

      ws.onclose = () => {
        if (unmounted) return;
        setWsConnected(false);
        reconnectTimer.current = window.setTimeout(connect, 2500);
      };
    };

    connect();
    return () => {
      unmounted = true;
      if (reconnectTimer.current) window.clearTimeout(reconnectTimer.current);
      if (wsRef.current) wsRef.current.close();
    };
  }, [applyFullState]);

  const startReplay = async (caseId: string, speed: PlaybackSpeed) => {
    setActionError(null);
    try {
      setObservations([]);
      setLayer2Scores([]);
      const st = await api.startReplay(caseId, speed);
      setReplay(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to start replay');
    }
  };

  const pauseReplay = async () => {
    setActionError(null);
    try {
      const st = await api.pauseReplay();
      setReplay(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to pause replay');
    }
  };

  const resumeReplay = async () => {
    setActionError(null);
    try {
      const st = await api.resumeReplay();
      setReplay(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to resume replay');
    }
  };

  const stopReplay = async () => {
    setActionError(null);
    try {
      const st = await api.stopReplay();
      setReplay(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to stop replay');
    }
  };

  const resetReplay = async (caseId?: string) => {
    setActionError(null);
    try {
      const st = await api.resetReplay(caseId);
      applyFullState(st);
      setObservations([]);
      setLayer2Scores([]);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to reset replay');
    }
  };

  const changeSpeed = async (speed: PlaybackSpeed) => {
    setActionError(null);
    try {
      const st = await api.setReplaySpeed(speed);
      setReplay(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to change speed');
    }
  };

  return (
    <ReplayContext.Provider
      value={{
        replay,
        observations,
        layer2Scores,
        scenarios,
        wsConnected,
        loadingScenarios,
        actionError,
        clearError: () => setActionError(null),
        refreshScenarios,
        refreshReplayState,
        startReplay,
        pauseReplay,
        resumeReplay,
        stopReplay,
        resetReplay,
        changeSpeed,
      }}
    >
      {children}
    </ReplayContext.Provider>
  );
};

export function useReplay(): ReplayContextValue {
  const ctx = useContext(ReplayContext);
  if (!ctx) throw new Error('useReplay must be used inside ReplayProvider');
  return ctx;
}
