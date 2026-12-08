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
import { useActiveReplay } from '../context/ActiveReplayContext';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';
import { motorApi } from '../services/motor_api';

export default function LiveMonitoring({ onMenuClick }) {
  const {
    sampleMode,
    assets,
    selectedAsset,
    selectedAssetId,
    setSelectedAssetId,
    simulateTelemetryTick,
  } = useSampleData();
  const replay = useActiveReplay();

  const [viewMode, setViewMode] = useState('single'); // 'single' | 'dual'
  const [appendedPoints, setAppendedPoints] = useState({});
  const [liveReadings, setLiveReadings] = useState(null);
  const [liveHistory, setLiveHistory] = useState([]);
  const [liveError, setLiveError] = useState('');

  const txAsset = assets.find((a) => a.type === 'Transformer') || assets[0];
  const motorAsset = assets.find((a) => a.type === 'Motor') || assets[1] || assets[0];

  useEffect(() => {
    if (!sampleMode) setViewMode('single');
  }, [sampleMode]);

  useEffect(() => {
    const handleSimulationResult = (event) => {
      const result = event.detail;
      if (!result || (result.transformerId && result.transformerId !== selectedAssetId)) return;
      setLiveReadings((previous) => ({
        ...(previous || {}),
        temperature: result.temperature,
        load_current: result.current,
        voltage: result.voltage,
        health_score: result.healthScore,
        status: result.healthStatus,
        thermal_stress_index: result.thermalStressIndex,
      }));
    };
    window.addEventListener('gridguard:simulation-result', handleSimulationResult);
    return () => window.removeEventListener('gridguard:simulation-result', handleSimulationResult);
  }, [selectedAssetId]);

  const baseSeries = React.useMemo(() => {
    if (!sampleMode && replay?.activeRunId && replay?.derived && selectedAsset.type === 'Transformer') {
      return replay.derived.validPoints.slice(-12).map((pt) => ({
        time: new Date(pt.timestamp).toLocaleTimeString([], { minute: '2-digit', second: '2-digit' }),
        temp: pt.oti,
        vib: 0,
      }));
    }
    if (!sampleMode) {
      return [...liveHistory].reverse().map((reading) => ({
        time: new Date(reading.timestamp).toLocaleTimeString([], { minute: '2-digit', second: '2-digit' }),
        temp: reading.temperature,
        vib: reading.vibration,
      })).filter((point) => point.temp != null || point.vib != null).slice(-12);
    }
    const baseTemp = selectedAsset.temperature;
    const baseVib = selectedAsset.vibration;
    return Array.from({ length: 12 }, (_, idx) => ({
      time: `-${(11 - idx) * 5}s`,
      temp: Number((baseTemp + Math.sin(idx * 0.6) * 0.8).toFixed(1)),
      vib: Number(Math.max(0.1, baseVib + Math.cos(idx * 0.7) * 0.12).toFixed(2)),
    }));
  }, [liveHistory, replay?.activeRunId, replay?.derived, sampleMode, selectedAsset.type, selectedAssetId, selectedAsset.temperature, selectedAsset.vibration]);

  const streamPoints = sampleMode
    ? [...baseSeries, ...(appendedPoints[selectedAssetId] || [])].slice(-12)
    : baseSeries;

  useEffect(() => {
    if (sampleMode) {
      setLiveReadings(null);
      setLiveHistory([]);
      setLiveError('');
      return undefined;
    }
    if (replay?.activeRunId && selectedAsset.type === 'Transformer') {
      if (replay.derived) {
        setLiveReadings({
          temperature: replay.derived.oti,
          ambient_temperature: replay.derived.ati,
          load_current: replay.derived.current,
          voltage: replay.derived.voltage,
          thermal_stress_index: replay.derived.thermalStressIndex,
          health_score: replay.derived.healthScore,
          status: replay.derived.status,
        });
      }
      setLiveError('');
      return undefined;
    }
    let active = true;
    const load = async () => {
      try {
        if (selectedAsset.type === 'Transformer') {
          const [summary, history] = await Promise.all([
            api.getDashboardSummary(selectedAssetId),
            api.getTelemetryHistory(selectedAssetId, '24h'),
          ]);
          if (!active) return;
          setLiveReadings(summary);
          setLiveHistory(Array.isArray(history) ? history : []);
          setLiveError('');
        } else {
          const [latestMotor, healthMotor] = await Promise.all([
            motorApi.getLatest('motor-A', 'LIVE'),
            motorApi.getHealth('motor-A', 'LIVE').catch(() => null),
          ]);
          if (!active) return;
          const r = latestMotor?.reading;
          setLiveReadings(
            r
              ? {
                  temperature: r.t_motor,
                  vibration: r.vibration_count,
                  load_current: r.current_mA != null ? Number((r.current_mA / 1000).toFixed(2)) : null,
                  voltage: r.voltage_V,
                  humidity: r.humidity,
                  ambient_temperature: r.t_amb,
                  thermal_stress_index: healthMotor?.latest?.score != null ? Number((1 - healthMotor.latest.score / 100).toFixed(2)) : null,
                }
              : null
          );
          setLiveHistory(
            r
              ? [{ timestamp: r.ts, temperature: r.t_motor, vibration: r.vibration_count, ambient_temperature: r.t_amb }]
              : []
          );
          setLiveError('');
        }
      } catch (err) {
        if (!active) return;
        setLiveReadings(null);
        setLiveHistory([]);
        setLiveError(err.message || 'Backend telemetry is unavailable.');
      }
    };
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [replay?.activeRunId, replay?.derived, sampleMode, selectedAssetId, selectedAsset.type]);

  const activeLive = sampleMode ? null : liveReadings;
  const activeTemp = sampleMode ? selectedAsset.temperature : activeLive?.temperature ?? null;
  const activeVib = sampleMode ? selectedAsset.vibration : activeLive?.vibration ?? null;
  const activeCurrent = sampleMode ? selectedAsset.current : activeLive?.load_current ?? null;
  const activeVoltage = sampleMode ? selectedAsset.voltage : activeLive?.voltage ?? null;
  const activeHumidity = sampleMode ? selectedAsset.humidity : activeLive?.humidity ?? null;
  const activeStress = sampleMode ? selectedAsset.thermalStressIndex : activeLive?.thermal_stress_index ?? null;
  const activeAmbient = sampleMode ? selectedAsset.ambientTemp : (activeLive?.ambient_temperature ?? liveHistory[0]?.ambient_temperature ?? null);

  const handleTick = async () => {
    if (!sampleMode) {
      if (selectedAsset.type !== 'Transformer') return;
      try {
        await api.triggerSimulateTick(selectedAssetId);
        setLiveError('');
      } catch (err) {
        setLiveError(err.message || 'Could not request a backend simulation tick.');
      }
      return;
    }
    simulateTelemetryTick(selectedAssetId);
    const time = new Date().toLocaleTimeString([], { minute: '2-digit', second: '2-digit' });
    setAppendedPoints((prev) => ({
      ...prev,
      [selectedAssetId]: [...(prev[selectedAssetId] || []).slice(-10), { time, temp: activeTemp, vib: activeVib }],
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
            disabled={!sampleMode && selectedAsset.type !== 'Transformer'}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[12px] font-medium gg-pill-outline cursor-pointer disabled:opacity-40"
          >
            <Zap className="w-3.5 h-3.5 text-[#C8A6DC]" />
            {sampleMode ? 'Simulate sample tick' : 'Simulate backend tick'}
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
            disabled={!sampleMode}
            className={`px-4 py-1.5 rounded-full text-[12px] font-medium transition-all cursor-pointer ${
              viewMode === 'dual'
                ? 'gg-pill-active-soft text-white'
                : 'gg-pill-outline text-[#A6A0B2]'
            } disabled:opacity-40`}
            title={!sampleMode ? 'Side-by-side sample twins are available only in sample mode.' : undefined}
          >
            Side-by-side 3D Twin
          </button>
        </div>

        <div className="inline-flex items-center gap-2 text-[11.5px] text-[#8E8999]">
          <Radio className="w-3.5 h-3.5 text-[#6FCF97]" />
          <span>{sampleMode ? 'Sample twin stream' : selectedAsset.type === 'Transformer' ? 'Backend Transformer stream' : 'Open Motor Monitor for backend stream'}</span>
        </div>
      </div>

      {liveError && !sampleMode && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-200">
          Backend telemetry unavailable: {liveError}
        </div>
      )}
      {!sampleMode && selectedAsset.type === 'Motor' && (
        <div className="gg-card p-4 text-sm text-slate-300">
          The backend Motor twin and sensor stream are available on <a className="text-violet-300 underline" href="/motor/monitor">Motor Monitor</a>.
        </div>
      )}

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
              motorState={sampleMode ? 'RUNNING' : 'UNKNOWN'}
              status={sampleMode ? selectedAsset.status : 'UNKNOWN'}
            />
          </div>
          <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
            <div>
              <h3 className="text-[14px] font-medium text-[#E9E4F0] mb-3">
                Motor sensor readings
              </h3>
              <div className="divide-y divide-white/[0.06] text-[12.5px]">
                {[
                  ['Body temperature', activeTemp == null ? '--' : `${activeTemp} °C`, activeTemp != null && activeTemp > 55 ? 'text-[#E5808A]' : 'text-[#6FCF97]'],
                  ['Ambient temp', activeAmbient == null ? '--' : `${activeAmbient} °C`, 'text-white'],
                  ['Supply voltage', activeVoltage == null ? '--' : `${activeVoltage} V`, 'text-white'],
                  ['Load current', activeCurrent == null ? '--' : `${activeCurrent} A`, 'text-[#C8A6DC]'],
                  ['Vibration', activeVib == null ? '--' : `${activeVib} mm/s`, 'text-white'],
                  ['Humidity', activeHumidity == null ? '--' : `${activeHumidity} %`, 'text-white'],
                  ['Thermal stress index', activeStress == null ? '--' : `${activeStress}`, 'text-white'],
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
              status={sampleMode ? selectedAsset.status : activeLive?.status || 'UNKNOWN'}
              healthScore={sampleMode ? null : activeLive?.health_score ?? null}
              thermalStressIndex={activeStress}
            />
          </div>
          <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
            <div>
              <h3 className="text-[14px] font-medium text-[#E9E4F0] mb-3">
                Transformer readings
              </h3>
              <div className="divide-y divide-white/[0.06] text-[12.5px]">
                {[
                  ['Oil temperature', activeTemp == null ? '--' : `${activeTemp} °C`, activeTemp != null && activeTemp > 60 ? 'text-[#E5808A]' : 'text-[#6FCF97]'],
                  ['Ambient temp', activeAmbient == null ? '--' : `${activeAmbient} °C`, 'text-white'],
                  ['Vibration level', activeVib == null ? '--' : `${activeVib} mm/s`, activeVib != null && activeVib > 1.8 ? 'text-[#D9A75A]' : 'text-white'],
                  ['Load current', activeCurrent == null ? '--' : `${activeCurrent} A`, 'text-[#C8A6DC]'],
                  ['Line voltage', activeVoltage == null ? '--' : `${activeVoltage} V`, 'text-white'],
                  ['Humidity', activeHumidity == null ? '--' : `${activeHumidity} %`, 'text-white'],
                  ['Thermal stress index', activeStress == null ? '--' : `${activeStress}`, activeStress != null && activeStress > 0.66 ? 'text-[#E5808A]' : 'text-white'],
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
            <span className="text-[12px] text-[#E5808A] font-medium tabular-nums">{activeTemp == null ? '--' : `${activeTemp} °C`}</span>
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
            <span className="text-[12px] text-[#C8A6DC] font-medium tabular-nums">{activeVib == null ? '--' : `${activeVib} mm/s`}</span>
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
