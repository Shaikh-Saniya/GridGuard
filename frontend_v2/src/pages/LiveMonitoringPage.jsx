import React, { useEffect, useState, useCallback } from 'react';
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts';
import { api } from '../services/api';
import { createWsUrl } from '../services/ws';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function LiveMonitoringPage({ transformerId }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);
  const [wsConnected, setWsConnected] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    setErr(null);
    api.getTelemetry(transformerId, 100)
      .then((d) => setRows(Array.isArray(d) ? d : []))
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [transformerId]);

  useEffect(() => {
    load();
    const ws = new WebSocket(createWsUrl(`/ws/transformers/${transformerId}`));
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onmessage = (ev) => {
      try {
        const frame = JSON.parse(ev.data);
        setRows((prev) => [...prev.slice(-99), frame]);
      } catch {
        // ignore malformed frame
      }
    };
    return () => ws.close();
  }, [transformerId, load]);

  if (loading) return <LoadingState />;
  if (err) return <ErrorState message={err} onRetry={load} />;

  const latest = rows[rows.length - 1] || {};

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-[#d4b2d8]">Live Monitoring</h1>
          <p className="text-xs text-[#9b8ea8]">Real-time transformer sensor data ({transformerId})</p>
        </div>
        <span className={`px-3 py-1 rounded-full text-xs font-medium ${wsConnected ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-300'}`}>
          {wsConnected ? '● Real-time' : '○ Polling / Reconnecting'}
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="gg-card p-5">
          <div className="text-xs text-[#9b8ea8]">Temperature</div>
          <div className="text-2xl font-semibold mt-1 mb-3">{latest.temperature ?? '--'} °C</div>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={rows}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="timestamp" hide />
                <YAxis stroke="#9b8ea8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
                <Area type="monotone" dataKey="temperature" stroke="#f43f5e" fill="rgba(244,63,94,0.2)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="gg-card p-5">
          <div className="text-xs text-[#9b8ea8]">Vibration</div>
          <div className="text-2xl font-semibold mt-1 mb-3">{latest.vibration ?? '--'} mm/s</div>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={rows}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="timestamp" hide />
                <YAxis stroke="#9b8ea8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
                <Area type="monotone" dataKey="vibration" stroke="#d4b2d8" fill="rgba(212,178,216,0.2)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="gg-card p-5 grid grid-cols-2 md:grid-cols-3 gap-4 text-sm">
        <div><span className="text-xs text-[#9b8ea8] block">Load Current</span>{latest.current ?? '--'} A</div>
        <div><span className="text-xs text-[#9b8ea8] block">Voltage</span>{latest.voltage ?? '--'} V</div>
        <div><span className="text-xs text-[#9b8ea8] block">Humidity</span>{latest.humidity ?? '--'} %</div>
        <div><span className="text-xs text-[#9b8ea8] block">Ambient Temp</span>{latest.ambient_temperature ?? '--'} °C</div>
        <div><span className="text-xs text-[#9b8ea8] block">Power Factor</span>{latest.power_factor ?? '--'}</div>
      </div>
    </div>
  );
}
