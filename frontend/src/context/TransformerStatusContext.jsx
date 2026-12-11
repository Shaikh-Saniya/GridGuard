import React, { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useActiveReplay } from './ActiveReplayContext';
import { api } from '../services/api';

/**
 * Authoritative Transformer anomaly status, shared by all Transformer pages.
 *
 * Sources of truth (in priority order):
 * 1. Transformer replay snapshot (/replay/active) while a replay is the
 *    primary target - backend-computed health/risk/Layer-2 status.
 * 2. Live dashboard summary (/dashboard/summary) - backend detection status
 *    ("Healthy" / "Warning" / "Critical") plus is_anomaly.
 *
 * Motor pages never consume this context, so the anomaly visual state cannot
 * leak into the Motor module.
 */
const TransformerStatusContext = createContext({
  mode: 'UNAVAILABLE',
  anomalyActive: false,
  severity: null,
  source: null,
  detail: null,
  checkedAt: null,
});

export const TRANSFORMER_STATUS_MODES = ['NORMAL', 'ANOMALY', 'CRITICAL', 'WARMING_UP', 'UNAVAILABLE'];

function deriveFromReplay(snapshot) {
  if (!snapshot) return { mode: 'UNAVAILABLE', severity: null, detail: null };
  const risk = String(snapshot.risk_category || '').toUpperCase();
  const l2Status = String(snapshot.layer2_status || '').toLowerCase();
  const health = snapshot.health_score;
  const l2Score = snapshot.layer2_score;

  if (l2Status === 'unavailable' && (health == null || l2Score == null)) {
    return { mode: 'UNAVAILABLE', severity: null, detail: 'Layer 2 monitoring unavailable for this replay' };
  }
  if (l2Status === 'warming_up' && (health == null || l2Score == null)) {
    return { mode: 'WARMING_UP', severity: null, detail: 'Frozen Layer 2 is warming up (no window score yet)' };
  }
  if (snapshot.is_anomaly || risk === 'CRITICAL' || risk === 'HIGH') {
    return {
      mode: risk === 'CRITICAL' ? 'CRITICAL' : 'ANOMALY',
      severity: risk === 'CRITICAL' ? 'CRITICAL' : 'ANOMALY',
      detail: `Replay ${snapshot.case_id || ''} · Layer 2 ${l2Status || 'scored'} · health ${health ?? 'n/a'}`.trim(),
    };
  }
  if (health == null) {
    return { mode: 'UNAVAILABLE', severity: null, detail: 'Replay snapshot has no scored reading yet' };
  }
  return { mode: 'NORMAL', severity: null, detail: `Replay ${snapshot.case_id || ''} · health ${health}`.trim() };
}

function deriveFromLive(summary) {
  if (!summary) return { mode: 'UNAVAILABLE', severity: null, detail: 'No transformer telemetry available' };
  const status = String(summary.status || '').toLowerCase();
  const risk = String(summary.risk_category || '').toUpperCase();
  if (summary.is_anomaly || status === 'critical' || risk === 'CRITICAL') {
    return {
      mode: status === 'critical' || risk === 'CRITICAL' ? 'CRITICAL' : 'ANOMALY',
      severity: status === 'critical' || risk === 'CRITICAL' ? 'CRITICAL' : 'ANOMALY',
      detail: `Live detection: reconstruction ${summary.reconstruction_error ?? 'n/a'} vs threshold · health ${summary.health_score ?? 'n/a'}`,
    };
  }
  if (status === 'warning') {
    // Health-band warning keeps the existing amber styling; it is not an
    // AI anomaly, so the interface must not turn red.
    return { mode: 'NORMAL', severity: null, detail: `Live health ${summary.health_score ?? 'n/a'} (warning band)` };
  }
  return { mode: 'NORMAL', severity: null, detail: `Live health ${summary.health_score ?? 'n/a'}` };
}

export function TransformerStatusProvider({ children }) {
  const replay = useActiveReplay();
  const [summary, setSummary] = useState(null);
  const [liveError, setLiveError] = useState(false);
  const [checkedAt, setCheckedAt] = useState(null);
  const inFlight = useRef(false);

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      if (inFlight.current) return;
      inFlight.current = true;
      try {
        const data = await api.getDashboardSummary();
        if (mounted) {
          setSummary(data);
          setLiveError(false);
          setCheckedAt(new Date().toISOString());
        }
      } catch {
        if (mounted) {
          setLiveError(true);
          setCheckedAt(new Date().toISOString());
        }
      } finally {
        inFlight.current = false;
      }
    };
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      mounted = false;
      window.clearInterval(timer);
    };
  }, []);

  const value = useMemo(() => {
    const replayActive = Boolean(replay?.activeRunId);
    const snapshot = replayActive ? replay?.derived : null;
    const base = replayActive && snapshot
      ? deriveFromReplay(
          {
            risk_category: snapshot.riskCategory,
            layer2_status: snapshot.l2Status,
            layer2_score: snapshot.l2Score,
            health_score: snapshot.healthScore,
            is_anomaly: snapshot.isAnomaly,
            case_id: snapshot.caseId ?? replay?.activeCaseId,
          },
        )
      : liveError
        ? { mode: 'UNAVAILABLE', severity: null, detail: 'Transformer backend unavailable' }
        : deriveFromLive(summary);
    return {
      ...base,
      anomalyActive: base.mode === 'ANOMALY' || base.mode === 'CRITICAL',
      source: replayActive ? 'REPLAY' : liveError ? null : 'LIVE',
      checkedAt,
    };
  }, [replay?.activeRunId, replay?.derived, replay?.activeCaseId, summary, liveError, checkedAt]);

  return (
    <TransformerStatusContext.Provider value={value}>
      {children}
    </TransformerStatusContext.Provider>
  );
}

export const useTransformerStatus = () => useContext(TransformerStatusContext);
