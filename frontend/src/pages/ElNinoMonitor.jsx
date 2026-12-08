import React, { useEffect, useMemo, useState } from 'react';
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine, ResponsiveContainer } from 'recharts';
import { Droplets, Gauge, Globe2, Sun, Wind } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import { useTransformer } from '../context/TransformerContext';
import { api } from '../services/api';

function MetricCard({ icon: Icon, label, value, unit, tone = 'violet' }) {
  const tones = {
    violet: 'border-violet-400/20 bg-violet-500/[0.08] text-violet-300',
    rose: 'border-rose-400/20 bg-rose-500/[0.08] text-rose-300',
    cyan: 'border-cyan-400/20 bg-cyan-500/[0.08] text-cyan-300',
    green: 'border-emerald-400/20 bg-emerald-500/[0.08] text-emerald-300',
  };
  return (
    <div className={`gg-card p-4 border ${tones[tone]}`}>
      <div className="flex items-center gap-3">
        <div className="rounded-xl border border-white/10 bg-black/20 p-2.5">
          <Icon className="h-4 w-4" />
        </div>
        <div>
          <p className="text-[11px] text-[#9C96A8]">{label}</p>
          <p className="mt-1 text-xl font-semibold text-white tabular-nums">{value}{unit}</p>
        </div>
      </div>
    </div>
  );
}

export default function ElNinoMonitor({ onMenuClick }) {
  const { selectedTransformer } = useTransformer();
  const [summary, setSummary] = useState(null);
  const [history, setHistory] = useState([]);
  const [transformerStatus, setTransformerStatus] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [environment, oni, anomaly] = await Promise.all([
          api.getEnvironmentSummary(),
          api.getOniHistory(),
          api.getAnomalyStatus(selectedTransformer).catch(() => null),
        ]);
        if (!active) return;
        setSummary(environment);
        setHistory(Array.isArray(oni?.oni_history) ? oni.oni_history : []);
        setTransformerStatus(anomaly?.current_result || null);
        setError('');
      } catch (err) {
        if (active) setError(err.message || 'Environmental data unavailable');
      } finally {
        if (active) setLoading(false);
      }
    };
    load();
    const timer = window.setInterval(load, 15000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [selectedTransformer]);

  const activePeriod = useMemo(() => history.length ? history[history.length - 1] : null, [history]);
  const oni = activePeriod?.oni ?? summary?.oni ?? 1.4;
  const statusText = activePeriod?.condition || summary?.status || 'El Niño (Moderate)';
  const chartData = history.length ? history : [
    { period: 'Jun', month: 'Jun', oni: 1.03 },
    { period: 'Jul', month: 'Jul', oni: 1.12 },
    { period: 'Aug', month: 'Aug', oni: 1.08 },
    { period: 'Sep', month: 'Sep', oni: 1.21 },
    { period: 'Oct', month: 'Oct', oni: 1.27 },
    { period: 'Nov', month: 'Nov', oni: 1.34 },
  ];

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="El Niño"
        titleAccent="Monitor"
        subtitle="Climate and environmental conditions around the transformer"
        onMenuClick={onMenuClick}
        rightContent={<span className="gg-pill-outline px-3 py-1.5 rounded-full text-[11px] text-[#A8A2B2]">Sample / live data</span>}
      />

      {error && (
        <div role="alert" className="gg-card border-l-4 border-amber-400 p-4 text-sm text-amber-200">
          Environmental API unavailable: {error}
        </div>
      )}

      <section className="grid grid-cols-1 lg:grid-cols-[1fr_1.7fr] gap-4">
        <article className="gg-card-glow-plum p-5 min-h-[260px] flex flex-col justify-between">
          <div>
            <p className="text-[12px] text-[#AAA3B5]">El Niño status</p>
            <p className="mt-4 text-4xl font-semibold text-[#F6EEF5]">{loading ? 'Loading' : 'Active'}</p>
            <p className="mt-2 text-sm text-[#B3A7B9]">{statusText}</p>
          </div>
          <div className="flex items-center justify-center">
            <div className="relative flex h-24 w-24 items-center justify-center rounded-full bg-[#D48EC8]/10 shadow-[0_0_36px_rgba(220,142,200,0.18)]">
              <div className="absolute h-16 w-16 rounded-full border border-dashed border-[#DCA4CE]/60" />
              <Globe2 className="h-7 w-7 text-[#E2A9D1]" />
            </div>
          </div>
        </article>

        <article className="gg-card p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[12px] text-[#AAA3B5]">Sea surface temperature (Niño 3.4)</p>
              <p className="mt-2 text-4xl font-semibold text-white tabular-nums">
                {Number.isFinite(Number(oni)) ? `${Number(oni) >= 0 ? '+' : ''}${Number(oni).toFixed(1)}` : 'N/A'} <span className="text-lg">°C</span>
              </p>
              <p className="mt-1 text-xs text-[#D7A1CA]">{Number(oni) > 0.5 ? 'Above normal' : 'Near normal'}</p>
            </div>
            <span className="gg-badge-warning rounded-full px-3 py-1 text-[10px]">NOAA CPC</span>
          </div>
          <div className="mt-4 h-36">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData} margin={{ top: 8, right: 8, left: -25, bottom: 0 }}>
                <defs>
                  <linearGradient id="elNinoArea" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#E6A7D3" stopOpacity={0.38} />
                    <stop offset="95%" stopColor="#E6A7D3" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
                <XAxis dataKey="period" stroke="#7B7587" fontSize={10} tickLine={false} />
                <YAxis stroke="#7B7587" fontSize={10} tickLine={false} domain={[-1.5, 2.5]} />
                <Tooltip contentStyle={{ background: '#17131D', border: '1px solid rgba(230,167,211,.25)', borderRadius: 10, fontSize: 12 }} />
                <ReferenceLine y={0.5} stroke="#E5808A" strokeDasharray="4 4" />
                <Area type="monotone" dataKey="oni" stroke="#E6A7D3" strokeWidth={2.5} fill="url(#elNinoArea)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </article>
      </section>

      <section>
        <h2 className="mb-3 text-sm font-medium text-[#E6E1EC]">Environmental conditions</h2>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <MetricCard icon={Sun} label="Ambient temperature" value={summary?.current_temp ?? '--'} unit=" °C" tone="rose" />
          <MetricCard icon={Droplets} label="Humidity" value={summary?.humidity ?? '--'} unit=" %" tone="violet" />
          <MetricCard icon={Wind} label="Wind speed" value={summary?.wind_speed ?? '--'} unit=" km/h" tone="cyan" />
          <MetricCard icon={Gauge} label="Pressure" value={summary?.pressure ?? '1008'} unit=" hPa" tone="green" />
        </div>
      </section>

      <section className="gg-card p-5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-white">El Niño outlook</p>
          <p className="mt-2 max-w-3xl text-xs leading-relaxed text-[#9C96A8]">
            El Niño conditions may raise ambient temperatures and increase transformer thermal stress. ONI is environmental context and is not used to alter raw sensor thresholds.
          </p>
        </div>
        {transformerStatus && (
          <div className="rounded-xl border border-violet-400/20 bg-violet-500/[0.08] px-4 py-3 text-right">
            <p className="text-[10px] text-[#AAA3B5]">Transformer AI</p>
            <p className="mt-1 text-sm font-semibold text-violet-200">{transformerStatus.status || (transformerStatus.is_anomaly ? 'Anomaly' : 'Normal')}</p>
          </div>
        )}
      </section>
    </div>
  );
}
