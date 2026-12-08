import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../services/api';

const ActiveReplayContext = createContext(null);
const TERMINAL_STATUSES = new Set(['COMPLETED', 'STOPPED', 'FAILED', 'FAILED(worker_lost)']);
const FROZEN_THRESHOLD = 1.2131887987199024;

export function ActiveReplayProvider({ children }) {
  const [activeRunId, setActiveRunId] = useState(null);
  const [activeCaseId, setActiveCaseId] = useState(null);
  const [deviceId, setDeviceId] = useState('T1');
  const [status, setStatus] = useState(null);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [totalReadings, setTotalReadings] = useState(0);
  const [events, setEvents] = useState([]);
  const [snapshot, setSnapshot] = useState(null);
  const lastSeqRef = useRef(0);

  const clearActiveRun = useCallback(() => {
    setActiveRunId(null);
    setActiveCaseId(null);
    setStatus(null);
    setCurrentIndex(0);
    setTotalReadings(0);
    setEvents([]);
    setSnapshot(null);
    lastSeqRef.current = 0;
  }, []);

  const setActiveRun = useCallback((runId, caseId, total = 0, dev = 'T1') => {
    setActiveRunId(runId);
    setActiveCaseId(caseId);
    setDeviceId(dev);
    setStatus('RUNNING');
    setCurrentIndex(0);
    setTotalReadings(total);
    setEvents([]);
    setSnapshot(null);
    lastSeqRef.current = 0;
  }, []);

  const stopActiveRun = useCallback(async () => {
    if (activeRunId) {
      await api.stopReplay(activeRunId).catch(() => null);
    }
    // Keep the last completed run and its snapshot visible on every page.
    // Clearing is an explicit action through resetReplay.
    setStatus('STOPPED');
  }, [activeRunId]);

  // Discover any active run on mount
  useEffect(() => {
    let mounted = true;
    api.getActiveReplay('T1')
      .then((res) => {
        if (!mounted) return;
        if (res?.run?.run_id) {
          setActiveRunId(res.run.run_id);
          setActiveCaseId(res.run.case_id);
          setDeviceId(res.run.device_id || 'T1');
          setStatus(res.run.status);
          setCurrentIndex(res.run.current_index || 0);
          setTotalReadings(res.run.total_readings || 0);
          setSnapshot(res.snapshot || null);
          lastSeqRef.current = 0;
          setEvents([]);
        }
      })
      .catch(() => null);
    return () => {
      mounted = false;
    };
  }, []);

  // Poll status & incremental events every 2 seconds while a run is active
  useEffect(() => {
    if (!activeRunId) return undefined;
    let mounted = true;
    let inFlight = false;

    const poll = async () => {
      if (inFlight) return;
      inFlight = true;
      try {
        const [st, evPage, activeRes] = await Promise.all([
          api.getReplayStatus(activeRunId),
          api.getReplayEvents(activeRunId, lastSeqRef.current),
          api.getActiveReplay(deviceId).catch(() => null),
        ]);
        if (!mounted) return;
        setStatus(st.status);
        setCurrentIndex(st.current_index || 0);
        setTotalReadings(st.total_readings || 0);
        if (activeRes?.snapshot) {
          setSnapshot(activeRes.snapshot);
        }
        if (evPage?.events?.length) {
          setEvents((prev) => {
            const seen = new Set(prev.map((e) => e.seq));
            const next = [...prev, ...evPage.events.filter((e) => !seen.has(e.seq))];
            next.sort((a, b) => a.seq - b.seq);
            return next;
          });
          lastSeqRef.current = Math.max(
            lastSeqRef.current,
            evPage.events[evPage.events.length - 1].seq,
          );
        }
        if (TERMINAL_STATUSES.has(st.status)) {
          setStatus(st.status);
        }
      } catch {
        // Ignore transient poll errors
      } finally {
        inFlight = false;
      }
    };

    poll();
    const timer = window.setInterval(poll, 2000);
    return () => {
      mounted = false;
      window.clearInterval(timer);
    };
  }, [activeRunId, deviceId, clearActiveRun]);

  const derived = useMemo(() => {
    if (!activeRunId) return null;

    // Preferred source of truth: the authoritative backend replay snapshot.
    // Every Transformer page reads the same /replay/active snapshot, so the
    // headline health/risk/thermal/Layer-2 values cannot drift per page.
    if (snapshot) {
      const toPoint = (pt) => ({
        seq: pt.seq,
        timestamp: pt.timestamp || pt.source_timestamp,
        ati: pt.ati,
        oti: pt.oti,
        diff: pt.diff,
        current: pt.current,
        voltage: pt.voltage,
        thermalStressIndex: pt.thermal_stress_index,
        layer2: pt.layer2 || {},
        l2Score: pt.layer2_score,
        l2Thresh: pt.layer2_threshold,
      });
      let validPoints = (snapshot.valid_points || []).map(toPoint);
      let scoredPoints = (snapshot.scored_l2_points || []).map(toPoint);
      if (validPoints.length === 0 && events.length > 0) {
        // Event-derived chart series only. Headline values stay on the backend snapshot.
        const eventPoints = [];
        for (const ev of events) {
          const p = ev.payload || {};
          const src = p.source_values || {};
          if (src.ATI == null || src.OTI == null || src.CURRENT_AGG == null || src.VOLTAGE_AGG == null) {
            continue;
          }
          const layer2 = p.layer2 || {};
          const l2Score = layer2.overall_score != null ? Number(layer2.overall_score) : null;
          eventPoints.push({
            seq: ev.seq,
            timestamp: ev.source_timestamp || ev.processed_at,
            ati: Number(src.ATI),
            oti: Number(src.OTI),
            diff: src.OTI_ATI_DIFF != null ? Number(src.OTI_ATI_DIFF) : Number((Number(src.OTI) - Number(src.ATI)).toFixed(2)),
            current: Number(src.CURRENT_AGG),
            voltage: Number(src.VOLTAGE_AGG),
            thermalStressIndex: null,
            layer2,
            l2Score,
            l2Thresh: layer2.threshold != null ? Number(layer2.threshold) : FROZEN_THRESHOLD,
          });
        }
        validPoints = eventPoints;
        scoredPoints = eventPoints.filter((pt) => pt.layer2.inference_status === 'ok' && pt.l2Score != null);
      }
      const allAlerts = (snapshot.all_l1_alert_events || []).map((a) => {
        const key = String(a.alert_id || a.rule_id);
        return {
          id: key,
          transformer_id: 'TX-101',
          alert_type: a.rule_id || 'L1_RULE',
          severity: String(a.max_severity || a.current_severity || 'WARNING').toUpperCase(),
          title: `[${activeCaseId}] ${a.rule_id}`,
          message: `Layer 1 rule ${a.rule_id} (${a.status}). Peak: ${a.peak_value ?? 'N/A'}`,
          timestamp: a.snapshot_timestamp || new Date().toISOString(),
          acknowledged: String(a.status || '').toUpperCase() === 'CLOSED',
          status: a.status,
          current_severity: a.current_severity,
        };
      });
      const activeAlerts = allAlerts.filter((a) =>
        ['ACTIVE', 'STALE', 'RECOVERING'].includes(String(a.status || '').toUpperCase()),
      );
      return {
        oti: snapshot.oti,
        ati: snapshot.ati,
        diff: snapshot.diff,
        current: snapshot.current,
        voltage: snapshot.voltage,
        thermalStressIndex: snapshot.thermal_stress_index ?? 0,
        thermalStressLevel: snapshot.thermal_stress_level,
        l2Score: snapshot.layer2_score,
        l2Thresh: snapshot.layer2_threshold ?? FROZEN_THRESHOLD,
        l2Status: snapshot.layer2_status || 'warming_up',
        validPoints,
        scoredPoints,
        allAlerts,
        activeAlerts,
        activeIncidents: snapshot.active_incidents || [],
        healthScore: snapshot.health_score,
        riskScore: snapshot.risk_score,
        riskCategory: snapshot.risk_category,
        status: snapshot.status,
        anomalyScore: snapshot.anomaly_score,
        isAnomaly: snapshot.is_anomaly,
        caseId: snapshot.case_id,
        runId: snapshot.run_id,
      };
    }

    if (events.length === 0) return null;
    const alertsMap = new Map();
    const incidentsMap = new Map();
    const validPoints = [];
    const scoredPoints = [];

    for (const ev of events) {
      const p = ev.payload || {};
      const src = p.source_values || {};
      const l1 = p.layer1 || {};
      const l2 = p.layer2 || {};
      const l3 = p.layer3 || [];

      for (const a of l1.alerts || []) {
        const key = String(a.alert_id || `${a.rule_id}_${ev.seq}`);
        alertsMap.set(key, {
          id: key,
          transformer_id: 'TX-101',
          alert_type: a.rule_id || 'L1_RULE',
          severity: String(a.max_severity || a.current_severity || 'WARNING').toUpperCase(),
          title: `[${activeCaseId}] ${a.rule_id}`,
          message: `Layer 1 rule ${a.rule_id} (${a.status}). Peak: ${a.peak_value ?? 'N/A'}`,
          timestamp: ev.source_timestamp || ev.processed_at || new Date().toISOString(),
          acknowledged: String(a.status || '').toUpperCase() === 'CLOSED',
          status: a.status,
          current_severity: a.current_severity,
        });
      }
      for (const inc of l3) {
        if (inc?.unified_incident_id) {
          incidentsMap.set(inc.unified_incident_id, inc);
        }
      }

      if (src.ATI != null && src.OTI != null && src.CURRENT_AGG != null && src.VOLTAGE_AGG != null) {
        const ati = Number(src.ATI);
        const oti = Number(src.OTI);
        const curr = Number(src.CURRENT_AGG);
        const volt = Number(src.VOLTAGE_AGG);
        const l2Score = l2.overall_score != null ? Number(l2.overall_score) : null;
        const l2Thresh = l2.threshold != null ? Number(l2.threshold) : FROZEN_THRESHOLD;
        const pt = {
          seq: ev.seq,
          timestamp: ev.source_timestamp || ev.processed_at || new Date().toISOString(),
          ati,
          oti,
          diff: src.OTI_ATI_DIFF != null ? Number(src.OTI_ATI_DIFF) : Number((oti - ati).toFixed(2)),
          current: curr,
          voltage: volt,
          thermalStressIndex: null,
          layer2: l2,
          l2Score,
          l2Thresh,
        };
        validPoints.push(pt);
        if (l2.inference_status === 'ok' && l2Score != null) {
          scoredPoints.push(pt);
        }
      }
    }

    const latest = validPoints[validPoints.length - 1] || null;
    const latestScored = scoredPoints[scoredPoints.length - 1] || null;
    const allAlerts = Array.from(alertsMap.values());
    const activeAlerts = allAlerts.filter((a) => !a.acknowledged);
    const activeIncidents = Array.from(incidentsMap.values()).filter((i) => i.status !== 'CLOSED');

    // Chart series only. Health, risk, thermal and Layer-2 status must come from
    // the backend replay snapshot; never recompute them in React.
    return {
      oti: latest?.oti ?? null,
      ati: latest?.ati ?? null,
      diff: latest?.diff ?? null,
      current: latest?.current ?? null,
      voltage: latest?.voltage ?? null,
      thermalStressIndex: null,
      thermalStressLevel: null,
      l2Score: latestScored?.l2Score ?? null,
      l2Thresh: latestScored?.l2Thresh ?? FROZEN_THRESHOLD,
      l2Status: (latestScored?.layer2?.detail?.event_state) || (latestScored?.layer2?.inference_status) || null,
      validPoints,
      scoredPoints,
      allAlerts,
      activeAlerts,
      activeIncidents,
      healthScore: null,
      riskScore: null,
      riskCategory: null,
      status: null,
      anomalyScore: null,
      isAnomaly: false,
    };
  }, [activeRunId, activeCaseId, events, snapshot]);

  return (
    <ActiveReplayContext.Provider
      value={{
        activeRunId,
        activeCaseId,
        deviceId,
        status,
        currentIndex,
        totalReadings,
        events,
        derived,
        setActiveRun,
        clearActiveRun,
        stopActiveRun,
      }}
    >
      {children}
    </ActiveReplayContext.Provider>
  );
}

export const useActiveReplay = () => useContext(ActiveReplayContext);
