import React, { useEffect, useState, useCallback } from 'react';
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts';
import { api } from '../services/api';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function ElNinoPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setErr(null);
    api.getEnvOniHistory()
      .then(setData)
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, []);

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
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">El Niño Monitor</h1>
        <p className="text-xs text-[#9b8ea8]">ENSO &amp; Ocean Niño Index (ONI) climate context</p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Status</div><div className="text-lg font-semibold mt-1">{s.status ?? '--'}</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">ONI</div><div className="text-lg font-semibold mt-1">{s.oni ?? '--'}</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">Ambient Temp</div><div className="text-lg font-semibold mt-1">{s.current_temp ?? '--'} °C</div></div>
        <div className="gg-card p-4"><div className="text-xs text-[#9b8ea8]">SST Anomaly</div><div className="text-lg font-semibold mt-1">{s.sea_surface_anomaly ?? '--'} °C</div></div>
      </div>

      <div className="gg-card p-5">
        <h2 className="text-sm font-semibold mb-4">ONI History</h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.oni_history || []}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="period" stroke="#9b8ea8" fontSize={11} />
              <YAxis stroke="#9b8ea8" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
              <Area type="monotone" dataKey="oni" stroke="#d4b2d8" fill="rgba(212,178,216,0.25)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
