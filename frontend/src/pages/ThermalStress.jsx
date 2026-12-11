import React, { useState, useEffect } from 'react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  ReferenceLine,
  LineChart,
  Line,
} from 'recharts';
import TopBar from '../components/layout/TopBar';
import TransformerAnomalyFrame from '../components/TransformerAnomalyFrame';

import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';

const SAMPLE_THERMAL_TREND = [
  { label: '6 d ago', stress: 0.42 },
  { label: '5 d ago', stress: 0.48 },
  { label: '4 d ago', stress: 0.55 },
  { label: '3 d ago', stress: 0.61 },
  { label: '2 d ago', stress: 0.69 },
  { label: '1 d ago', stress: 0.74 },
  { label: 'today', stress: 0.78 },
];

const SAMPLE_ONI_TREND = [
  { period: 'OND 2025', oni: 0.7 },
  { period: 'NDJ 2025', oni: 1.0 },
  { period: 'DJF 2026', oni: 1.4 },
  { period: 'JFM 2026', oni: 1.5 },
  { period: 'FMA 2026', oni: 1.3 },
  { period: 'MAM 2026', oni: 1.1 },
];

export default function ThermalStress({ onMenuClick }) {
  const { sampleMode, assets, selectedAsset, selectedAssetId, setSelectedAssetId } = useSampleData();
  const [liveThermal, setLiveThermal] = useState(null);
  const [liveOni, setLiveOni] = useState(null);
  const [liveError, setLiveError] = useState('');

  useEffect(() => {
    if (sampleMode) {
      setLiveError('');
      return;
    }
    if (selectedAsset.type !== 'Transformer') {
      setLiveThermal(null);
      setLiveError('Thermal stress backend endpoint only evaluates Transformer assets.');
      return;
    }
    // Always fetch from the backend: during an active (or last completed)
    // transformer replay the same endpoint returns the backend-computed
    // replay-snapshot trend, so the graph never duplicates the formula
    // client-side and never labels replay values as live.
    let active = true;
    const load = () => {
      api.getThermalStress(selectedAssetId, '7 Days')
        .then((r) => {
          if (active) {
            setLiveThermal(r);
            setLiveError('');
          }
        })
        .catch((err) => {
          if (active) {
            setLiveThermal(null);
            setLiveError(err.message || 'Thermal stress data unavailable from backend.');
          }
        });
    };
    load();
    api.getOniHistory()
      .then((res) => { if (active) setLiveOni(res.oni_history); })
      .catch(() => { if (active) setLiveOni(null); });
    const timer = window.setInterval(load, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [sampleMode, selectedAsset.type, selectedAssetId]);

  const activeThermal = sampleMode ? null : liveThermal;
  const activeOni = sampleMode ? null : liveOni;
  const stressIndex = sampleMode
    ? (selectedAsset.thermalStressIndex ?? 0.78)
    : (activeThermal?.stress_index != null ? Number(activeThermal.stress_index) : null);
  const ambientTemp = sampleMode
    ? (selectedAsset.ambientTemp ?? 36.4)
    : (activeThermal?.summary?.ambient_temperature ?? 0);
  const assetTemp = sampleMode
    ? (selectedAsset.temperature ?? 68.2)
    : (activeThermal?.summary?.transformer_temperature ?? 0);
  const tempRise = Number((assetTemp - ambientTemp).toFixed(1));
  const level = stressIndex == null ? 'No data' : stressIndex >= 0.67 ? 'High' : stressIndex >= 0.34 ? 'Moderate' : 'Low';

  const trendSeries = sampleMode
    ? SAMPLE_THERMAL_TREND.map((p, idx) =>
        idx === SAMPLE_THERMAL_TREND.length - 1 ? { ...p, stress: stressIndex } : p
      )
    : (activeThermal?.trend?.length
        ? activeThermal.trend
            // Backend already returns chronological per-reading points computed
            // with the authoritative formula; dedupe timestamps and keep nulls
            // out so no misleading lines are drawn across missing values.
            .filter((p, idx, all) => p.stress_index != null && (idx === 0 || all[idx - 1].timestamp !== p.timestamp))
            .map((p) => ({
              label: p.date_label,
              stress: Number(p.stress_index),
              timestamp: p.timestamp,
            }))
        : (stressIndex != null ? [{ label: 'Current', stress: stressIndex }] : []));
  const thermalDataSource = sampleMode
    ? 'DEMO'
    : activeThermal?.source === 'REPLAY'
      ? `REPLAY · ${activeThermal.case_id || 'replay run'}`
      : 'LIVE';

  const oniSeries = sampleMode
    ? SAMPLE_ONI_TREND
    : (activeOni?.length
        ? activeOni.map((r) => ({ period: r.period, oni: r.oni }))
        : []);
  const latestOni = oniSeries.length ? Number(oniSeries[oniSeries.length - 1].oni) : 1.4;
  const oniPhase = latestOni >= 0.5 ? `El Niño Active (+${latestOni.toFixed(1)} °C)` : latestOni <= -0.5 ? `La Niña (${latestOni.toFixed(1)} °C)` : 'Neutral';
  const temperatureTrend = activeThermal?.temperature_trend?.length
    ? activeThermal.temperature_trend.map((pt) => ({
        label: pt.date_label,
        ambient: pt.ambient_temperature,
        transformer: pt.transformer_temperature,
      }))
    : [];

  const stressPct = stressIndex == null ? 0 : Math.min(100, Math.max(0, Math.round(stressIndex * 100)));

  return (
    <TransformerAnomalyFrame>
    <div className="space-y-5">
      <TopBar
        titleWhite="Thermal &"
        titleAccent="Climate"
        subtitle={`Ambient heatwave impact & Oceanic Niño Index context · ${selectedAssetId}`}
        onMenuClick={onMenuClick}
        rightContent={
          <div className="flex items-center gap-2">
            {assets.slice(0, 3).map((a) => (
              <button
                key={a.id}
                onClick={() => setSelectedAssetId(a.id)}
                className={`px-3.5 py-1.5 rounded-full text-[12px] font-medium transition-all cursor-pointer ${
                  selectedAssetId === a.id
                    ? 'gg-pill-active-soft text-white'
                    : 'gg-pill-outline text-[#A6A0B2]'
                }`}
              >
                {a.id}
              </button>
            ))}
          </div>
        }
      />

      {/* Top Row: Thermal Stress Gauge + Summary + ONI Context */}
      {!sampleMode && liveError && (
        <div role="alert" className="gg-card border-l-4 border-amber-400 p-4 text-sm text-amber-200">
          {liveError}
        </div>
      )}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Stress Level Card (4 cols) */}
        <div className="lg:col-span-4 gg-card-glow-plum p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="text-[13.5px] font-medium text-[#E9E4F0]">Thermal stress index</span>
            <span
              className={`px-3 py-0.5 rounded-full text-[11px] font-medium ${
                level === 'High'
                  ? 'gg-badge-critical'
                  : level === 'Moderate'
                  ? 'gg-badge-warning'
                  : 'gg-badge-normal'
              }`}
            >
              {level}
            </span>
          </div>

          <div className="my-4">
            <span className="text-[40px] font-semibold text-white leading-none tabular-nums">
              {stressIndex == null ? '--' : stressIndex.toFixed(2)}
            </span>
            <span className="text-[13px] text-[#8E8999] ml-2">/ 1.00</span>
          </div>

          <div className="space-y-2">
            <div className="relative h-2 rounded-full bg-white/[0.06] overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{
                  width: `${stressPct}%`,
                  background: 'linear-gradient(90deg, #6FCF97 0%, #D9A75A 50%, #E5808A 100%)',
                }}
              />
            </div>
            <div className="flex justify-between text-[10px] text-[#8E8999]">
              <span>Low (0–0.33)</span>
              <span>Moderate (0.34–0.66)</span>
              <span>High (0.67–1.0)</span>
            </div>
          </div>
        </div>

        {/* Summary Metrics (4 cols) */}
        <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
          <h3 className="text-[13.5px] font-medium text-[#E9E4F0] mb-3">Thermal breakdown</h3>
          <div className="divide-y divide-white/[0.06] text-[12.5px]">
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-[#8E8999]">Ambient temperature</span>
              <span className="text-[#D9A75A] font-medium tabular-nums">{ambientTemp} °C</span>
            </div>
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-[#8E8999]">{selectedAsset.tempLabel}</span>
              <span className="text-[#E5808A] font-medium tabular-nums">{assetTemp} °C</span>
            </div>
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-[#8E8999]">Temperature rise (ΔT)</span>
              <span className="text-white font-medium tabular-nums">+{tempRise} °C</span>
            </div>
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-[#8E8999]">El Niño phase</span>
              <span className="text-[#C8A6DC] font-medium">{oniPhase}</span>
            </div>
          </div>
        </div>

        {/* Climate Context Note (4 cols) */}
        <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-[13.5px] font-medium text-[#E9E4F0]">Oceanic Niño Index</span>
              <span className="px-2.5 py-0.5 rounded-full text-[11px] gg-badge-warning">
                {latestOni >= 0.5 ? 'El Niño Active' : latestOni <= -0.5 ? 'La Niña Active' : 'ENSO Neutral'}
              </span>
            </div>
            <p className="text-[32px] font-semibold text-white leading-none tabular-nums">
              {latestOni >= 0 ? '+' : ''}{latestOni.toFixed(1)} °C
            </p>
            <p className="text-[12px] text-[#8E8999] mt-3 leading-relaxed">
              ONI provides regional climate context for elevated ambient baseline temperatures. It is tracked alongside asset telemetry and does not alter raw sensor thresholds.
            </p>
          </div>
          <div className="pt-3 border-t border-white/[0.06] flex justify-between text-[11.5px] text-[#8E8999]">
            <span>NOAA CPC 3-mo mean</span>
            <span className="text-white">Threshold +0.5 °C</span>
          </div>
        </div>
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="gg-card p-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14px] font-medium text-[#E9E4F0]">
              Thermal stress index trend
            </h3>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[10px] font-medium ${
                thermalDataSource.startsWith('REPLAY')
                  ? 'border border-violet-400/30 bg-violet-500/10 text-violet-200'
                  : thermalDataSource === 'LIVE'
                    ? 'gg-badge-normal'
                    : 'gg-badge-warning'
              }`}
            >
              {thermalDataSource}
            </span>
          </div>
          <div className="h-56 w-full">
            {trendSeries.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={trendSeries} margin={{ top: 10, right: 10, left: -24, bottom: 0 }}>
                <defs>
                  <linearGradient id="stressArea" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#E5808A" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#E5808A" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
                <XAxis dataKey="label" stroke="#7B7587" fontSize={11} tickLine={false} />
                <YAxis domain={[0, 1]} stroke="#7B7587" fontSize={11} tickLine={false} axisLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#17131D',
                    borderColor: 'rgba(200,166,220,0.25)',
                    borderRadius: '10px',
                    color: '#F3F0F7',
                    fontSize: '12px',
                  }}
                />
                <ReferenceLine y={0.67} stroke="#E5808A" strokeDasharray="4 4" />
                <Area type="monotone" dataKey="stress" stroke="#E5808A" strokeWidth={2} fill="url(#stressArea)" connectNulls={false} />
              </AreaChart>
            </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-sm text-[#777181]">
                No valid thermal stress data is available
              </div>
            )}
          </div>
        </div>

        <div className="gg-card p-5">
          <h3 className="text-[14px] font-medium text-[#E9E4F0] mb-4">
            Ambient vs transformer temperature
          </h3>
          <div className="h-56 w-full">
            {temperatureTrend.length ? (
              <ResponsiveContainer width="100%" height="100%">
              <LineChart data={temperatureTrend} margin={{ top: 10, right: 10, left: -24, bottom: 0 }}>
                <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
                <XAxis dataKey="label" stroke="#7B7587" fontSize={11} tickLine={false} minTickGap={24} />
                <YAxis stroke="#7B7587" fontSize={11} tickLine={false} axisLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#17131D',
                    borderColor: 'rgba(200,166,220,0.25)',
                    borderRadius: '10px',
                    color: '#F3F0F7',
                    fontSize: '12px',
                  }}
                  formatter={(value, name) => [`${Number(value).toFixed(1)} °C`, name === 'ambient' ? 'Ambient' : 'Transformer']}
                />
                <Line type="monotone" dataKey="ambient" name="ambient" stroke="#D9A75A" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="transformer" name="transformer" stroke="#E5808A" strokeWidth={2} dot={false} />
              </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-sm text-[#777181]">
                Temperature history unavailable from backend
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
    </TransformerAnomalyFrame>
  );
}
