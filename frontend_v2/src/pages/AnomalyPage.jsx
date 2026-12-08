import React, { useEffect, useState, useCallback } from 'react';
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine } from 'recharts';
import { api } from '../services/api';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function AnomalyPage({ transformerId }) {
  const [anomaly, setAnomaly] = useState(null);
  const [modelStatus, setModelStatus] = useState(null);
  const [rules, setRules] = useState(null);
  const [incidents, setIncidents] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setErr(null);
    Promise.all([
      api.getAnomaly(transformerId),
      api.getModelStatus(transformerId),
      api.getRulesStatus(),
      api.getIncidents(),
    ])
      .then(([a, m, r, inc]) => {
        setAnomaly(a);
        setModelStatus(m);
        setRules(r);
        setIncidents(inc);
      })
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [transformerId]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingState />;
  if (err) return <ErrorState message={err} onRetry={load} />;

  const cur = anomaly?.current_result || {};

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">AI Anomaly Detection (3-Layer)</h1>
        <p className="text-xs text-[#9b8ea8]">Layer 1 Rules, Frozen 5-Feature Layer 2 LSTM-VAE, Layer 3 Incidents</p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Anomaly Score</div><div className="text-xl font-semibold mt-1">{cur.anomaly_score ?? '--'}</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Reconstruction Error</div><div className="text-xl font-semibold mt-1">{cur.reconstruction_error ?? '--'}</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Threshold</div><div className="text-xl font-semibold mt-1">{cur.threshold ?? modelStatus?.threshold ?? '--'}</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Model Runtime</div><div className="text-sm font-semibold mt-1 text-[#d4b2d8]">{modelStatus?.runtime_status ?? anomaly?.model_status ?? '--'}</div></div>
      </div>

      <div className="gg-card p-5">
        <h2 className="text-sm font-semibold mb-4">Reconstruction Error History</h2>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={anomaly?.reconstruction_history || []}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="timestamp" hide />
              <YAxis stroke="#9b8ea8" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
              {cur.threshold != null && <ReferenceLine y={cur.threshold} stroke="#f43f5e" strokeDasharray="4 4" />}
              <Area type="monotone" dataKey="value" stroke="#d4b2d8" fill="rgba(212,178,216,0.25)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="gg-card p-5">
          <h2 className="text-sm font-semibold mb-3">Layer 1 Rules ({rules?.engine_status || 'unknown'})</h2>
          <div className="space-y-2 text-xs">
            {(rules?.rule_results || []).map((r) => (
              <div key={r.rule_id} className="flex justify-between p-2 rounded-lg bg-white/3">
                <span>{r.rule_id} · {r.rule_name}</span>
                <span className="text-[#d4b2d8]">{r.status} ({r.severity})</span>
              </div>
            ))}
          </div>
        </div>

        <div className="gg-card p-5">
          <h2 className="text-sm font-semibold mb-3">Layer 3 Unified Incidents</h2>
          <div className="space-y-2 text-xs">
            {(Array.isArray(incidents) ? incidents : incidents?.incidents || []).slice(0, 6).map((inc) => (
              <div key={inc.incident_id || inc.id} className="flex justify-between p-2 rounded-lg bg-white/3">
                <span>{inc.incident_id || inc.id}</span>
                <span className="text-amber-300">{inc.status} · {inc.severity}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
