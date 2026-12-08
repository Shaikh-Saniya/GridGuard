import React, { useEffect, useState, useCallback } from 'react';
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine } from 'recharts';
import { api } from '../services/api';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function ThermalStressPage({ transformerId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setErr(null);
    api.getThermalStress(transformerId, '7 Days')
      .then(setData)
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [transformerId]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingState />;
  if (err) return <ErrorState message={err} onRetry={load} />;
  if (!data) return null;

  const s = data.summary || {};

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">Thermal Stress Analysis</h1>
        <p className="text-xs text-[#9b8ea8]">Impact of high ambient temperature on {transformerId}</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="gg-card p-5">
          <div className="text-xs text-[#9b8ea8]">Thermal Stress Level</div>
          <div className="text-3xl font-semibold mt-2 text-rose-400">{data.thermal_stress_level}</div>
          <div className="text-xs text-[#b8adc2] mt-1">Index {data.stress_index} on a 0–1 scale</div>
        </div>
        <div className="gg-card p-5 space-y-2 text-sm">
          <div className="flex justify-between"><span className="text-[#9b8ea8]">Ambient temperature</span><span>{s.ambient_temperature ?? '--'} °C</span></div>
          <div className="flex justify-between"><span className="text-[#9b8ea8]">Transformer temperature</span><span>{s.transformer_temperature ?? '--'} °C</span></div>
          <div className="flex justify-between"><span className="text-[#9b8ea8]">Temperature rise</span><span>{s.temperature_rise ?? '--'} °C</span></div>
          <div className="flex justify-between"><span className="text-[#9b8ea8]">Thermal stress index</span><span className="text-rose-400">{s.thermal_stress_index ?? '--'}</span></div>
        </div>
      </div>

      <div className="gg-card p-5">
        <h2 className="text-sm font-semibold mb-4">Thermal stress trend (dashed = 0.6)</h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.trend || []}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="date_label" stroke="#9b8ea8" fontSize={11} />
              <YAxis domain={[0, 1]} stroke="#9b8ea8" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
              <ReferenceLine y={0.6} stroke="#fbbf24" strokeDasharray="4 4" />
              <Area type="monotone" dataKey="stress_index" stroke="#f43f5e" fill="rgba(244,63,94,0.2)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
