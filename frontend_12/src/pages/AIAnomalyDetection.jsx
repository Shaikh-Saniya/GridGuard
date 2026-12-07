import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  ReferenceLine,
  ReferenceArea,
} from 'recharts';
import TopBar from '../components/layout/TopBar';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';

export default function AIAnomalyDetection({ onMenuClick }) {
  const navigate = useNavigate();
  const {
    sampleMode,
    assets,
    selectedAsset,
    selectedAssetId,
    setSelectedAssetId,
    reconstructionHistory24,
  } = useSampleData();

  const [viewWindow, setViewWindow] = useState('24 runs');
  const [liveAnomaly, setLiveAnomaly] = useState(null);

  useEffect(() => {
    if (sampleMode || selectedAsset.type !== 'Transformer') return;
    let active = true;
    api.getAnomalyStatus(selectedAssetId)
      .then((res) => { if (active) setLiveAnomaly(res); })
      .catch(() => { if (active) setLiveAnomaly(null); });
    return () => { active = false; };
  }, [sampleMode, selectedAssetId, selectedAsset.type]);

  const curr = sampleMode || selectedAsset.type !== 'Transformer' ? null : liveAnomaly?.current_result;
  const errVal = curr?.reconstruction_error ?? selectedAsset.reconstructionError ?? 0.3155;
  const threshold = curr?.threshold ?? selectedAsset.threshold ?? 0.2432;
  const ratio = Number((errVal / threshold).toFixed(2));
  const isHighRisk = errVal >= threshold;

  // Position marker on 4-zone bar (0 to 2.0x mapped to 0..100%)
  const markerPct = Math.min(96, Math.max(4, (ratio / 2.0) * 100));

  const featureShares =
    selectedAsset.type === 'Motor'
      ? [
          { label: 'Body temperature', pct: 48 },
          { label: 'Supply current', pct: 34 },
          { label: 'Vibration events', pct: 18 },
        ]
      : [
          { label: 'Temperature deviation', pct: 64 },
          { label: 'Current', pct: 23 },
          { label: 'Voltage', pct: 13 },
        ];

  const seriesData =
    viewWindow === '7 d'
      ? [
          { idx: 1, label: '6 d ago', value: 0.145, is_anomaly: false },
          { idx: 2, label: '5 d ago', value: 0.162, is_anomaly: false },
          { idx: 3, label: '4 d ago', value: 0.194, is_anomaly: false },
          { idx: 4, label: '3 d ago', value: 0.221, is_anomaly: false },
          { idx: 5, label: '2 d ago', value: 0.268, is_anomaly: true },
          { idx: 6, label: '1 d ago', value: 0.295, is_anomaly: true },
          { idx: 7, label: 'today', value: errVal, is_anomaly: errVal > threshold },
        ]
      : selectedAsset.type === 'Motor'
      ? reconstructionHistory24.map((pt, i) => ({
          ...pt,
          value: Number((0.11 + (i % 5) * 0.012).toFixed(4)),
          is_anomaly: false,
        }))
      : reconstructionHistory24;

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="AI Anomaly"
        titleAccent="Detection"
        subtitle={`LSTM autoencoder on the last 96 readings · ${selectedAssetId}`}
        onMenuClick={onMenuClick}
        showSampleToggle={false}
        rightContent={
          <div className="flex items-center gap-2">
            {assets.slice(0, 3).map((asset) => (
              <button
                key={asset.id}
                onClick={() => setSelectedAssetId(asset.id)}
                className={`px-4 py-1.5 rounded-full text-[12px] font-medium transition-all cursor-pointer ${
                  selectedAssetId === asset.id
                    ? 'gg-pill-active-soft text-white'
                    : 'gg-pill-outline text-[#A6A0B2]'
                }`}
              >
                {asset.id}
              </button>
            ))}
          </div>
        }
      />

      {/* Top 3-Column Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Card 1: Reconstruction Error (5 cols) */}
        <div className="lg:col-span-5 gg-card-glow-plum p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="text-[14px] font-medium text-[#E9E4F0]">Reconstruction error</span>
            <span
              className={`px-3 py-0.5 rounded-full text-[11px] font-medium ${
                isHighRisk ? 'gg-badge-critical' : 'gg-badge-normal'
              }`}
            >
              {isHighRisk ? 'High risk' : 'Normal'}
            </span>
          </div>

          <div className="mt-4 flex items-baseline gap-2.5 flex-wrap">
            <span className="text-[38px] font-semibold text-white leading-none tabular-nums">
              {errVal.toFixed(4)}
            </span>
            <span className="text-[12.5px] text-[#9E98AA] tabular-nums">
              threshold {threshold.toFixed(4)} · {ratio.toFixed(2)}×
            </span>
          </div>

          {/* 4-Zone Segmented Risk Gauge Bar */}
          <div className="my-5">
            <div className="relative h-2 rounded-full overflow-visible flex gap-0.5">
              <div className="h-full w-[35%] rounded-l-full bg-[#3A6852]" />
              <div className="h-full w-[15%] bg-[#6E5C3E]" />
              <div className="h-full w-[30%] bg-[#7B454F]" />
              <div className="h-full w-[20%] rounded-r-full bg-[#662D37]" />
              {/* Indicator Needle */}
              <div
                className="absolute -top-1.5 w-[3px] h-5 rounded-full bg-white shadow-[0_0_8px_rgba(255,255,255,0.8)] transition-all duration-500"
                style={{ left: `calc(${markerPct}% - 1.5px)` }}
              />
            </div>
            <div className="flex items-center justify-between text-[9.5px] text-[#8E8999] tracking-wide mt-2">
              <span>LOW · under 0.7×</span>
              <span>MEDIUM</span>
              <span>HIGH · 1–1.6×</span>
              <span>CRITICAL</span>
            </div>
          </div>

          <p className="text-[12px] text-[#A9A3B5] leading-relaxed">
            {isHighRisk
              ? 'The model could not rebuild the last 24 hours well. Temperature deviation was the hardest signal to rebuild, under heatwave conditions.'
              : 'Signal patterns match the learned healthy baseline across the 24-hour window with low reconstruction error.'}
          </p>
        </div>

        {/* Card 2: Which Signal Moved Most (4 cols) */}
        <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
          <div>
            <h3 className="text-[14px] font-medium text-[#E9E4F0] mb-4">
              Which signal moved most
            </h3>

            <div className="space-y-4">
              {featureShares.map((feat) => (
                <div key={feat.label} className="space-y-1.5">
                  <div className="flex items-center justify-between text-[12px]">
                    <span className="text-[#D4CEE0]">{feat.label}</span>
                    <span className="text-white font-medium tabular-nums">{feat.pct}%</span>
                  </div>
                  <div className="w-full h-2 rounded-full bg-white/[0.06] overflow-hidden">
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{
                        width: `${feat.pct}%`,
                        background:
                          feat.pct > 50
                            ? 'linear-gradient(90deg, #C8A6DC 0%, #E2B8F0 100%)'
                            : feat.pct > 20
                            ? 'rgba(200, 166, 220, 0.55)'
                            : 'rgba(200, 166, 220, 0.35)',
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <p className="text-[11px] text-[#8E8999] mt-4">
            Share of reconstruction error per feature (sample)
          </p>
        </div>

        {/* Card 3: Model Specs (3 cols) */}
        <div className="lg:col-span-3 gg-card p-5 flex flex-col justify-between">
          <h3 className="text-[14px] font-medium text-[#E9E4F0] mb-3">Model</h3>
          <div className="divide-y divide-white/[0.06] text-[12px]">
            {[
              ['Type', 'LSTM autoencoder'],
              ['Input', '96 steps × 3'],
              ['Window', '24 h at 15 min'],
              ['Threshold', '95th pct of normal'],
              ['Validation loss', '0.0825'],
            ].map(([k, v]) => (
              <div key={k} className="py-2.5 flex items-center justify-between gap-2">
                <span className="text-[#8E8999]">{k}</span>
                <span className="text-white font-medium text-right tabular-nums">{v}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Middle Full-Width Chart: Reconstruction Error Over Time */}
      <div className="gg-card p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="text-[14.5px] font-medium text-[#E9E4F0]">
              Reconstruction error over time
            </h3>
            <div className="flex flex-wrap items-center gap-4 mt-1.5 text-[11.5px] text-[#A6A0B2]">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-[#B4A7D6]" />
                Normal
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-[#E5808A]" />
                Above threshold
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-4 border-t border-dashed border-[#D9A75A]" />
                Threshold {threshold.toFixed(4)}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {['24 runs', '7 d'].map((tab) => (
              <button
                key={tab}
                onClick={() => setViewWindow(tab)}
                className={`px-3.5 py-1 rounded-full text-[11.5px] font-medium transition-all cursor-pointer ${
                  viewWindow === tab ? 'gg-pill-active-soft' : 'gg-pill-outline text-[#9B95A6]'
                }`}
              >
                {tab}
              </button>
            ))}
          </div>
        </div>

        <div className="h-60 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={seriesData} margin={{ top: 10, right: 16, left: -18, bottom: 0 }}>
              <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
              <ReferenceArea y1={threshold} y2={0.4} fill="rgba(229, 128, 138, 0.05)" />
              <XAxis
                dataKey="label"
                stroke="#7B7587"
                fontSize={11}
                tickLine={false}
                interval="preserveStartEnd"
                tickFormatter={(val) => (val === 'oldest' || val === 'latest' || val.includes('ago') || val === 'today' ? val : '')}
              />
              <YAxis
                domain={[0, 0.4]}
                ticks={[0, 0.2, 0.4]}
                tickFormatter={(v) => (v === 0 ? '0' : v.toFixed(2))}
                stroke="#7B7587"
                fontSize={11}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#17131D',
                  borderColor: 'rgba(200,166,220,0.25)',
                  borderRadius: '12px',
                  color: '#F3F0F7',
                  fontSize: '12px',
                }}
                formatter={(val) => [Number(val).toFixed(4), 'Reconstruction Error']}
              />
              <ReferenceLine
                y={threshold}
                stroke="#D9A75A"
                strokeDasharray="4 4"
                strokeWidth={1.5}
              />
              <Line
                type="linear"
                dataKey="value"
                stroke="rgba(255,255,255,0.22)"
                strokeWidth={1.5}
                dot={(props) => {
                  const { cx, cy, payload, index } = props;
                  if (cx == null || cy == null) return null;
                  const fill = payload.value > threshold ? '#E5808A' : '#B8A8D8';
                  return (
                    <circle
                      key={`dot-${index}`}
                      cx={cx}
                      cy={cy}
                      r={4}
                      fill={fill}
                      stroke="#120F16"
                      strokeWidth={1}
                    />
                  );
                }}
                activeDot={{ r: 6 }}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Bottom Explanation Banner */}
      <div className="gg-card-glow-bottom p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h3 className="text-[14px] font-medium text-white">What this means</h3>
          <p className="text-[12.5px] text-[#B3ADC0] mt-1 max-w-3xl leading-relaxed">
            {isHighRisk
              ? 'The last day of readings does not look like the normal days the model learned from. The biggest difference is temperature above the seasonal expectation, which points to heat stress rather than an electrical fault.'
              : 'All recent sensor windows closely match historical operating patterns. No heat-stress or electrical anomaly signature is currently elevated.'}
          </p>
        </div>

        <button
          onClick={() => navigate('/predictive-maintenance')}
          className="px-5 py-2.5 rounded-full text-[12.5px] gg-btn-primary shrink-0 cursor-pointer"
        >
          Open maintenance plan
        </button>
      </div>
    </div>
  );
}
