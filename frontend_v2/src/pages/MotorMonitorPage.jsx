import React, { useEffect, useState, useCallback } from 'react';
import { api } from '../services/api';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function MotorMonitorPage({ motorSource }) {
  const [overview, setOverview] = useState(null);
  const [reading, setReading] = useState(null);
  const [rules, setRules] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setErr(null);
    Promise.all([
      api.getMotorOverview('motor-A', motorSource),
      api.getMotorLatestReading('motor-A', motorSource),
      api.getMotorRules('motor-A', motorSource),
    ])
      .then(([ov, rd, rl]) => {
        setOverview(ov);
        setReading(rd?.reading || null);
        setRules(Array.isArray(rl) ? rl : []);
      })
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [motorSource]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingState />;
  if (err) return <ErrorState message={err} onRetry={load} />;

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">Motor Monitor (motor-A · {motorSource})</h1>
        <p className="text-xs text-[#9b8ea8]">Health, telemetry, and rules R1–R7</p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Health Score</div><div className="text-xl font-semibold mt-1">{overview?.health_score ?? '--'}</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Health Band</div><div className="text-xl font-semibold mt-1 text-[#d4b2d8]">{overview?.health_band ?? '--'}</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Motor Temp</div><div className="text-xl font-semibold mt-1">{reading?.t_motor ?? '--'} °C</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Current</div><div className="text-xl font-semibold mt-1">{reading?.current_mA ?? '--'} mA</div></div>
      </div>

      <div className="gg-card p-5">
        <h2 className="text-sm font-semibold mb-3">Motor Rules R1–R7</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
          {rules.map((r) => (
            <div key={r.rule_id} className="p-2.5 rounded-lg bg-white/4 flex justify-between">
              <span>{r.rule_id} · {r.reason}</span>
              <span className="text-[#d4b2d8]">{r.status} ({r.level || 'Normal'})</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
