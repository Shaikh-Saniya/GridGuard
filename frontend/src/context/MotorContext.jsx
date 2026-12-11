import React, { createContext, useContext, useEffect, useState } from 'react';
import useMotorLive, { resetConnectionOrdering } from '../hooks/useMotorLiveData';
import { motorApi } from '../services/motor_api';
import { formatMotorTimestamp } from '../utils/motorTime';
import {
  DEMO_HEALTH_TREND,
  DEMO_RULES_FALLBACK,
  DEMO_TELEMETRY_TREND,
} from '../utils/motorFallback';

const MotorContext = createContext(null);

export function MotorProvider({ children, motorId = 'motor-A', source = 'LIVE' }) {
  const { reading, status, lastUpdatedAt, pendingUpdate } = useMotorLive(motorId, source);
  const [healthHistory, setHealthHistory] = useState([]);
  const [telemetryHistory, setTelemetryHistory] = useState([]);
  const [alerts, setAlerts] = useState([]);

  // Reset ordering when source changes
  useEffect(() => {
    resetConnectionOrdering(motorId, source);
  }, [source]);

  useEffect(() => {
    let active = true;
    const loadExtras = async () => {
      const [hRes, rRes, aRes] = await Promise.all([
        motorApi.getHealth(motorId, source).catch(() => null),
        motorApi.getReadings(motorId, source, 48).catch(() => null),
        motorApi.getAlerts(motorId, source).catch(() => null),
      ]);
      if (!active) return;
      if (Array.isArray(hRes?.history) && hRes.history.length > 0) {
        setHealthHistory(
          hRes.history.map((item) => ({
            time: formatMotorTimestamp(item.ts),
            score: item.score,
            status: item.status,
            provisional: Boolean(item.provisional),
          })),
        );
      }
      if (Array.isArray(rRes) && rRes.length > 0) {
        setTelemetryHistory(
          [...rRes].reverse().map((item) => ({
            time: formatMotorTimestamp(item.ts),
            ambient: item.t_amb,
            motor: item.t_motor,
          })),
        );
      }
      if (Array.isArray(aRes)) {
        setAlerts(aRes);
      }
    };

    loadExtras();
    const timer = window.setInterval(loadExtras, 8000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [motorId, source, reading?.timestamp]);

  const isDemo = Boolean(reading?.is_demo);
  const rules = !isDemo && Array.isArray(reading?.rules) && reading.rules.length > 0
    ? reading.rules
    : DEMO_RULES_FALLBACK;

  const isSimulationOrReplay = source !== 'LIVE';
  const monitoringFailedSensor = reading?.monitoring_failed_sensor;
  const monitoringOk = reading?.monitoring_ok ?? true;
  const criticalCount = reading?.critical_count ?? 0;
  const primaryReason = reading?.primary_reason;
  const evaluationComplete = reading?.evaluation_complete ?? false;
  const partial = reading?.partial ?? false;

  return (
    <MotorContext.Provider
      value={{
        motorId,
        source,
        reading,
        status,
        lastUpdatedAt,
        pendingUpdate,
        isDemo,
        isSimulationOrReplay,
        rules,
        healthHistory: healthHistory.length > 0 ? healthHistory : DEMO_HEALTH_TREND,
        healthHistoryIsDemo: healthHistory.length === 0,
        telemetryHistory: telemetryHistory.length > 0 ? telemetryHistory : DEMO_TELEMETRY_TREND,
        telemetryHistoryIsDemo: telemetryHistory.length === 0,
        alerts,
        monitoringFailedSensor,
        monitoringOk,
        criticalCount,
        primaryReason,
        evaluationComplete,
        partial,
      }}
    >
      {children}
    </MotorContext.Provider>
  );
}

export function useMotorContext() {
  return useContext(MotorContext);
}
