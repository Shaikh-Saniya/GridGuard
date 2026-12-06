import React, { useState, useEffect } from 'react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import { Radio, Zap } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import Transformer3DView from '../components/visualization/Transformer3DView';
import Motor3DView from '../components/visualization/Motor3DView';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';

export default function LiveMonitoring({ onMenuClick }) {
  const {
    sampleMode,
    assets,
    selectedAsset,
    selectedAssetId,
    setSelectedAssetId,
    simulateTelemetryTick,
  } = useSampleData();

  const [viewMode, setViewMode] = useState('single'); // 'single' | 'dual'
  const [appendedPoints, setAppendedPoints] = useState({});
  const [liveReadings, setLiveReadings] = useState(null);

  const txAsset = assets.find((a) => a.type === 'Transformer') || assets[0];
  const motorAsset = assets.find((a) => a.type === 'Motor') || assets[1] || assets[0];

  const baseSeries = React.useMemo(() => {
    const baseTemp = selectedAsset.temperature;
    const baseVib = selectedAsset.vibration;
    return Array.from({ length: 12 }, (_, idx) => ({
      time: `-${(11 - idx) * 5}s`,
      temp: Number((baseTemp + Math.sin(idx * 0.6) * 0.8).toFixed(1)),
      vib: Number(Math.max(0.1, baseVib + Math.cos(idx * 0.7) * 0.12).toFixed(2)),
    }));
  }, [selectedAssetId, selectedAsset.temperature, selectedAsset.vibration]);

  const streamPoints = [...baseSeries, ...(appendedPoints[selectedAssetId] || [])].slice(-12);

  useEffect(() => {
    if (sampleMode || selectedAsset.type !== 'Transformer') return;
    let active = true;
    api.getDashboardSummary(selectedAssetId)
      .then((res) => { if (active) setLiveReadings(res); })
      .catch(() => { if (active) setLiveReadings(null); });
    return () => { active = false; };
  }, [sampleMode, selectedAssetId, selectedAsset.type]);

  const activeLive = sampleMode || selectedAsset.type !== 'Transformer' ? null : liveReadings;
  const activeTemp = activeLive?.temperature ?? selectedAsset.temperature;
  const activeVib = activeLive?.vibration ?? selectedAsset.vibration;
  const activeCurrent = activeLive?.load_current ?? selectedAsset.current;
  const activeVoltage = activeLive?.voltage ?? selectedAsset.voltage;
  const activeHumidity = activeLive?.humidity ?? selectedAsset.humidity;
  const activeStress = activeLive?.thermal_stress_index ?? selectedAsset.thermalStressIndex;

  const handleTick = () => {
    simulateTelemetryTick(selectedAssetId);
    const tStr = new Date().toLocaleTimeString([], { minute: '2-digit', second: '2-digit' });
    setAppendedPoints((prev) => ({
      ...prev,
      [selectedAssetId]: [
        ...(prev[selectedAssetId] || []).slice(-10),
        { time: tStr, temp: activeTemp, vib: activeVib },
      ],
    }));
  };

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Live"
        titleAccent="Monitoring"
        subtitle={`Real-time telemetry & interactive 3D digital twins · ${
          viewMode === 'dual' ? 'TX-101 + MOTOR-01' : selectedAssetId
        }`}
        onMenuClick={onMenuClick}
        rightContent={
          <button
            onClick={handleTick}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[12px] font-medium gg-pill-outline cursor-pointer"
          >
            <Zap className="w-3.5 h-3.5 text-[#C8A6DC]" />
            Simulate tick
          </button>
        }
      />

      {/* Asset & 3D View Switcher Pills */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {assets.map((asset) => (
            <button
              key={asset.id}
              onClick={() => {
                setSelectedAssetId(asset.id);
                setViewMode('single');
              }}
              className={`px-4 py-1.5 rounded-full text-[12px] font-medium transition-all cursor-pointer ${
                viewMode === 'single' && selectedAssetId === asset.id
                  ? 'gg-pill-active-soft text-white'
                  : 'gg-pill-outline text-[#A6A0B2]'
              }`}
            >
              {asset.id} ({asset.type})
            </button>
          ))}
          <button
            onClick={() => setViewMode('dual')}
            className={`px-4 py-1.5 rounded-full text-[12px] font-medium transition-all cursor-pointer ${
              viewMode === 'dual'
                ? 'gg-pill-active-soft text-white'
                : 'gg-pill-outline text-[#A6A0B2]'
            }`}
          >
            Side-by-side 3D Twin
          </button>
        </div>

        <div className="inline-flex items-center gap-2 text-[11.5px] text-[#8E8999]">
          <Radio className="w-3.5 h-3.5 text-[#6FCF97]" />
          <span>{sampleMode ? 'Sample twin stream' : 'Backend live stream'}</span>
        </div>
      </div>

      {/* 3D Three.js Stage */}
      {viewMode === 'dual' ? (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <Transformer3DView
            assetId={txAsset.id}
            temperature={txAsset.temperature}
            vibration={txAsset.vibration}
            current={txAsset.current}
            voltage={txAsset.voltage}
            humidity={txAsset.humidity}
            status={txAsset.status}
            compact
          />
          <Motor3DView
            assetId={motorAsset.id}
            temperature={motorAsset.temperature}
            vibration={motorAsset.vibration}
            current={motorAsset.current}
            voltage={motorAsset.voltage}
            humidity={motorAsset.humidity}
            motorState="RUNNING"
            status={motorAsset.status}
            compact
          />
        </div>
      ) : selectedAsset.type === 'Motor' ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-8">
            <Motor3DView
              assetId={selectedAsset.id}
              temperature={activeTemp}
              vibration={activeVib}
              current={activeCurrent}
              voltage={activeVoltage}
              humidity={activeHumidity}
              motorState="RUNNING"
              status={selectedAsset.status}
            />
          </div>
          <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
            <div>
              <h3 className="text-[14px] font-medium text-[#E9E4F0] mb-3">
                Motor sensor readings
              </h3>
              <div className="divide-y divide-white/[0.06] text-[12.5px]">
                {[
                  ['Body temperature', `${activeTemp} °C`, activeTemp > 55 ? 'text-[#E5808A]' : 'text-[#6FCF97]'],
                  ['Ambient temp', `${selectedAsset.ambientTemp ?? 28.3} °C`, 'text-white'],
                  ['Supply voltage', `${activeVoltage} V`, 'text-white'],
                  ['Load current', `${activeCurrent} A`, 'text-[#C8A6DC]'],
                  ['Vibration', `${activeVib} mm/s`, 'text-white'],
                  ['Humidity', `${activeHumidity} %`, 'text-white'],
                  ['Thermal stress index', `${activeStress}`, 'text-white'],
                ].map(([label, val, tone]) => (
                  <div key={label} className="py-3 flex items-center justify-between">
                    <span className="text-[#8E8999]">{label}</span>
                    <span className={`font-medium tabular-nums ${tone}`}>{val}</span>
                  </div>
                ))}
              </div>
            </div>
            <p className="text-[11px] text-[#8E8999] mt-3">
              ESP32-01 · DS18B20, DHT22, INA219, SW-420
            </p>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-8">
            <Transformer3DView
              assetId={selectedAsset.id}
              temperature={activeTemp}
              vibration={activeVib}
              current={activeCurrent}
              voltage={activeVoltage}
              humidity={activeHumidity}
              status={selectedAsset.status}
            />
          </div>
          <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
            <div>
              <h3 className="text-[14px] font-medium text-[#E9E4F0] mb-3">
                Transformer readings
              </h3>
              <div className="divide-y divide-white/[0.06] text-[12.5px]">
                {[
                  ['Oil temperature', `${activeTemp} °C`, activeTemp > 60 ? 'text-[#E5808A]' : 'text-[#6FCF97]'],
                  ['Ambient temp', `${selectedAsset.ambientTemp ?? 36.4} °C`, 'text-white'],
                  ['Vibration level', `${activeVib} mm/s`, activeVib > 1.8 ? 'text-[#D9A75A]' : 'text-white'],
                  ['Load current', `${activeCurrent} A`, 'text-[#C8A6DC]'],
                  ['Line voltage', `${activeVoltage} V`, 'text-white'],
                  ['Humidity', `${activeHumidity} %`, 'text-white'],
                  ['Thermal stress index', `${activeStress}`, activeStress > 0.66 ? 'text-[#E5808A]' : 'text-white'],
                ].map(([label, val, tone]) => (
                  <div key={label} className="py-3 flex items-center justify-between">
                    <span className="text-[#8E8999]">{label}</span>
                    <span className={`font-medium tabular-nums ${tone}`}>{val}</span>
                  </div>
                ))}
              </div>
            </div>
            <p className="text-[11px] text-[#8E8999] mt-3">
              Synced to LSTM autoencoder window (96 steps)
            </p>
          </div>
        </div>
      )}

      {/* Bottom Live Sparkline Charts */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="gg-card p-5">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[13.5px] font-medium text-[#E9E4F0]">Temperature trend (°C)</span>
            <span className="text-[12px] text-[#E5808A] font-medium tabular-nums">{activeTemp} °C</span>
          </div>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={streamPoints} margin={{ top: 6, right: 8, left: -24, bottom: 0 }}>
                <defs>
                  <linearGradient id="liveTempGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#E5808A" stopOpacity={0.28} />
                    <stop offset="95%" stopColor="#E5808A" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
                <XAxis dataKey="time" stroke="#7B7587" fontSize={10.5} tickLine={false} />
                <YAxis stroke="#7B7587" fontSize={10.5} tickLine={false} axisLine={false} domain={['auto', 'auto']} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#17131D',
                    borderColor: 'rgba(200,166,220,0.25)',
                    borderRadius: '10px',
                    color: '#F3F0F7',
                    fontSize: '12px',
                  }}
                />
                <Area type="monotone" dataKey="temp" stroke="#E5808A" strokeWidth={2} fill="url(#liveTempGrad)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="gg-card p-5">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[13.5px] font-medium text-[#E9E4F0]">Vibration trend (mm/s)</span>
            <span className="text-[12px] text-[#C8A6DC] font-medium tabular-nums">{activeVib} mm/s</span>
          </div>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={streamPoints} margin={{ top: 6, right: 8, left: -24, bottom: 0 }}>
                <defs>
                  <linearGradient id="liveVibGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#C8A6DC" stopOpacity={0.28} />
                    <stop offset="95%" stopColor="#C8A6DC" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
                <XAxis dataKey="time" stroke="#7B7587" fontSize={10.5} tickLine={false} />
                <YAxis stroke="#7B7587" fontSize={10.5} tickLine={false} axisLine={false} domain={[0, 'auto']} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#17131D',
                    borderColor: 'rgba(200,166,220,0.25)',
                    borderRadius: '10px',
                    color: '#F3F0F7',
                    fontSize: '12px',
                  }}
                />
                <Area type="monotone" dataKey="vib" stroke="#C8A6DC" strokeWidth={2} fill="url(#liveVibGrad)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
