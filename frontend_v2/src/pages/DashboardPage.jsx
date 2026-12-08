import React, { useEffect, useState, useCallback } from 'react';
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts';
import { api } from '../services/api';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function DashboardPage({ transformerId }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    setErr(null);
    api.getDashboardSummary(transformerId, '7 Days')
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

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">Dashboard</h1>
        <p className="text-xs text-[#9b8ea8]">Overview of transformer health</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="gg-card p-4">
          <div className="text-xs text-[#9b8ea8]">Transformer ID</div>
          <div className="text-xl font-semibold mt-1">{data.transformer_id}</div>
        </div>
        <div className="gg-card p-4">
          <div className="text-xs text-[#9b8ea8]">Status</div>
          <div className="text-xl font-semibold mt-1 text-emerald-400">{data.status}</div>
        </div>
        <div className="gg-card p-4">
          <div className="text-xs text-[#9b8ea8]">Health Score</div>
          <div className="text-xl font-semibold mt-1">{data.health_score}%</div>
        </div>
        <div className="gg-card p-4">
          <div className="text-xs text-[#9b8ea8]">Last Updated</div>
          <div className="text-sm font-medium mt-1">
            {data.last_updated ? new Date(data.last_updated).toLocaleString() : '--'}
          </div>
        </div>
      </div>

      <div className="gg-card p-5">
        <h2 className="text-sm font-semibold mb-4">Key parameters</h2>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="p-3 rounded-xl bg-white/3 border border-white/5">
            <div className="text-xs text-[#9b8ea8]">Temperature</div>
            <div className="text-lg font-semibold mt-1">{data.temperature ?? '--'} °C</div>
          </div>
          <div className="p-3 rounded-xl bg-white/3 border border-white/5">
            <div className="text-xs text-[#9b8ea8]">Vibration</div>
            <div className="text-lg font-semibold mt-1">{data.vibration ?? '--'} mm/s</div>
          </div>
          <div className="p-3 rounded-xl bg-white/3 border border-white/5">
            <div className="text-xs text-[#9b8ea8]">Load Current</div>
            <div className="text-lg font-semibold mt-1">{data.load_current ?? '--'} A</div>
          </div>
          <div className="p-3 rounded-xl bg-white/3 border border-white/5">
            <div className="text-xs text-[#9b8ea8]">Humidity</div>
            <div className="text-lg font-semibold mt-1">{data.humidity ?? '--'} %</div>
          </div>
        </div>
      </div>

      <div className="gg-card p-5">
        <h2 className="text-sm font-semibold mb-4">Health score trend</h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.health_trend || []}>
              <defs>
                <linearGradient id="healthGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#d4b2d8" stopOpacity={0.35} />
                  <stop offset="95%" stopColor="#d4b2d8" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="date_label" stroke="#9b8ea8" fontSize={11} />
              <YAxis domain={[0, 100]} stroke="#9b8ea8" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
              <Area type="monotone" dataKey="health_score" stroke="#d4b2d8" fill="url(#healthGrad)" strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
