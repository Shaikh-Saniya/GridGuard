import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { createMotorWebSocketUrl, motorApi } from '../services/motorApi';
import type {
  MotorAlertRecord,
  MotorDeviceStatus,
  MotorFeatureRecord,
  MotorHealthRecord,
  MotorOverviewData,
  MotorProtectiveTripRecord,
  MotorReadingRecord,
  MotorRuleStatusRecord,
  MotorRuntimeStateRecord,
  MotorSource,
  MotorStateTransitionRecord,
} from '../types/motor';

export interface MotorHistoryPoint {
  ts: string;
  timeLabel: string;
  t_amb: number | null;
  t_motor: number | null;
  expected_temp_C: number | null;
  humidity: number | null;
  current_mA: number | null;
  voltage_V: number | null;
  power_W: number | null;
  residual_K: number | null;
  ewma_residual_K: number | null;
  vibration_rate_per_min: number | null;
  degree_minutes_window: number;
}

interface MotorContextValue {
  motorId: string;
  source: MotorSource;
  setSource: (source: MotorSource) => void;
  overview: MotorOverviewData | null;
  latestReading: MotorReadingRecord | null;
  latestFeature: MotorFeatureRecord | null;
  health: MotorHealthRecord | null;
  healthHistory: MotorHealthRecord[];
  dq: { score: number; valid_sensors: number; total_sensors: number } | null;
  rules: MotorRuleStatusRecord[];
  runtime: MotorRuntimeStateRecord | null;
  transitions: MotorStateTransitionRecord[];
  trips: MotorProtectiveTripRecord[];
  alerts: MotorAlertRecord[];
  devices: MotorDeviceStatus[];
  historyPoints: MotorHistoryPoint[];
  config: Record<string, any> | null;
  wsConnected: boolean;
  error: string | null;
  refreshAll: () => Promise<void>;
}

const MotorContext = createContext<MotorContextValue | null>(null);

function formatPoint(
  reading: MotorReadingRecord | null,
  feature: MotorFeatureRecord | null
): MotorHistoryPoint | null {
  if (!reading) return null;
  const ts = reading.ts;
  return {
    ts,
    timeLabel: ts.slice(11, 19),
    t_amb: feature?.t_amb ?? reading.t_amb,
    t_motor: feature?.t_motor ?? reading.t_motor,
    expected_temp_C: feature?.expected_temp_C ?? null,
    humidity: feature?.humidity ?? reading.humidity,
    current_mA: feature?.current_mA ?? reading.current_mA,
    voltage_V: feature?.voltage_V ?? reading.voltage_V,
    power_W: feature?.power_W ?? reading.power_W,
    residual_K: feature?.residual_K ?? null,
    ewma_residual_K: feature?.ewma_residual_K ?? null,
    vibration_rate_per_min: feature?.vibration_rate_per_min ?? null,
    degree_minutes_window: feature?.degree_minutes_window ?? 0,
  };
}

export const MotorProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [motorId] = useState<string>('motor-A');
  const [source, setSource] = useState<MotorSource>('LIVE');
  const [overview, setOverview] = useState<MotorOverviewData | null>(null);
  const [latestReading, setLatestReading] = useState<MotorReadingRecord | null>(null);
  const [latestFeature, setLatestFeature] = useState<MotorFeatureRecord | null>(null);
  const [health, setHealth] = useState<MotorHealthRecord | null>(null);
  const [healthHistory, setHealthHistory] = useState<MotorHealthRecord[]>([]);
  const [dq, setDq] = useState<{ score: number; valid_sensors: number; total_sensors: number } | null>(null);
  const [rules, setRules] = useState<MotorRuleStatusRecord[]>([]);
  const [runtime, setRuntime] = useState<MotorRuntimeStateRecord | null>(null);
  const [transitions, setTransitions] = useState<MotorStateTransitionRecord[]>([]);
  const [trips, setTrips] = useState<MotorProtectiveTripRecord[]>([]);
  const [alerts, setAlerts] = useState<MotorAlertRecord[]>([]);
  const [devices, setDevices] = useState<MotorDeviceStatus[]>([]);
  const [historyPoints, setHistoryPoints] = useState<MotorHistoryPoint[]>([]);
  const [config, setConfig] = useState<Record<string, any> | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<number | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      const [ov, hist, healthRes, dqRes, rulesRes, stateRes, alertsRes, devRes] = await Promise.all([
        motorApi.getOverview(motorId, source),
        motorApi.getReadingHistory(motorId, source, 120),
        motorApi.getHealth(motorId, source),
        motorApi.getDataQuality(motorId, source),
        motorApi.getRulesStatus(motorId, source),
        motorApi.getState(motorId, source),
        motorApi.getAlerts({ motor_id: motorId, source, limit: 50 }),
        motorApi.listDevices(motorId),
      ]);
      setOverview(ov);
      setLatestReading(ov.latest_reading);
      setLatestFeature(ov.latest_feature);
      setHealth(healthRes.latest);
      setHealthHistory(healthRes.history || []);
      setDq(dqRes);
      setRules(rulesRes || []);
      setRuntime(stateRes.runtime);
      setTransitions(stateRes.transitions || []);
      setTrips(stateRes.protective_trips || []);
      setAlerts(alertsRes || []);
      setDevices(devRes || []);

      const pts = [...hist]
        .reverse()
        .map((row) => formatPoint(row.reading, row.feature))
        .filter((p): p is MotorHistoryPoint => p !== null);
      setHistoryPoints(pts);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load motor telemetry');
    }
  }, [motorId, source]);

  useEffect(() => {
    motorApi.getConfig().then(setConfig).catch(() => {});
  }, []);

  useEffect(() => {
    void refreshAll();
    const poll = window.setInterval(() => {
      void refreshAll();
    }, 3000);

    let unmounted = false;
    const connect = () => {
      if (unmounted) return;
      const ws = new WebSocket(createMotorWebSocketUrl(motorId, source));
      wsRef.current = ws;

      ws.onopen = () => {
        if (!unmounted) setWsConnected(true);
      };

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.reading_id) {
            void refreshAll();
          }
        } catch {
          // ignore malformed payload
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
      window.clearInterval(poll);
      if (reconnectTimer.current) window.clearTimeout(reconnectTimer.current);
      if (wsRef.current) wsRef.current.close();
    };
  }, [motorId, source, refreshAll]);

  return (
    <MotorContext.Provider
      value={{
        motorId,
        source,
        setSource,
        overview,
        latestReading,
        latestFeature,
        health,
        healthHistory,
        dq,
        rules,
        runtime,
        transitions,
        trips,
        alerts,
        devices,
        historyPoints,
        config,
        wsConnected,
        error,
        refreshAll,
      }}
    >
      {children}
    </MotorContext.Provider>
  );
};

export function useMotor(): MotorContextValue {
  const ctx = useContext(MotorContext);
  if (!ctx) throw new Error('useMotor must be used inside MotorProvider');
  return ctx;
}
