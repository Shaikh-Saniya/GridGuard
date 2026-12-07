import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check, Play, Upload } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';

const PRESET_SCENARIOS = [
  {
    id: 'normal',
    title: 'Verified normal baseline',
    desc: 'Healthy operating temperatures, low vibration, nominal load',
    tx: { temperature: 45.2, vibration: 0.65, current: 118.4, voltage: 230.0, thermalStressIndex: 0.25, reconstructionError: 0.142 },
    motor: { temperature: 34.4, vibration: 0.38, current: 0.21, voltage: 12.05, thermalStressIndex: 0.22, reconstructionError: 0.128 },
  },
  {
    id: 'heatwave',
    title: 'El Niño heatwave stress',
    desc: 'Elevated ambient heat pushing oil & body temps past threshold',
    tx: { temperature: 68.2, vibration: 2.35, current: 156.8, voltage: 228.4, thermalStressIndex: 0.78, reconstructionError: 0.3155 },
    motor: { temperature: 58.6, vibration: 1.65, current: 0.48, voltage: 11.8, thermalStressIndex: 0.72, reconstructionError: 0.289 },
  },
  {
    id: 'overload',
    title: 'Peak grid overload',
    desc: 'High load current draw with rising winding temperature',
    tx: { temperature: 73.4, vibration: 2.85, current: 245.0, voltage: 219.2, thermalStressIndex: 0.86, reconstructionError: 0.362 },
    motor: { temperature: 64.2, vibration: 2.15, current: 0.74, voltage: 11.4, thermalStressIndex: 0.81, reconstructionError: 0.334 },
  },
  {
    id: 'bearing',
    title: 'Mechanical vibration fault',
    desc: 'Bearing wear spike detected on SW-420 & stator housing',
    tx: { temperature: 54.0, vibration: 3.45, current: 132.0, voltage: 229.5, thermalStressIndex: 0.44, reconstructionError: 0.278 },
    motor: { temperature: 47.8, vibration: 3.12, current: 0.35, voltage: 12.0, thermalStressIndex: 0.48, reconstructionError: 0.294 },
  },
];

export default function DataSimulation({ onMenuClick }) {
  const navigate = useNavigate();
  const {
    sampleMode,
    assets,
    selectedAsset,
    selectedAssetId,
    setSelectedAssetId,
    applySimulationOverride,
  } = useSampleData();

  const [activeScenario, setActiveScenario] = useState('heatwave');
  const [form, setForm] = useState({
    temperature: selectedAsset.temperature,
    vibration: selectedAsset.vibration,
    current: selectedAsset.current,
    voltage: selectedAsset.voltage,
  });
  const [feedback, setFeedback] = useState('');

  const handleSelectAsset = (id) => {
    setSelectedAssetId(id);
    const a = assets.find((item) => item.id === id);
    if (a) {
      setForm({
        temperature: a.temperature,
        vibration: a.vibration,
        current: a.current,
        voltage: a.voltage,
      });
    }
  };

  const runPreset = async (preset) => {
    setActiveScenario(preset.id);
    const payload = selectedAsset.type === 'Motor' ? preset.motor : preset.tx;
    setForm({
      temperature: payload.temperature,
      vibration: payload.vibration,
      current: payload.current,
      voltage: payload.voltage,
    });
    applySimulationOverride(selectedAssetId, payload);
    if (!sampleMode && selectedAsset.type === 'Transformer') {
      await api.runScenarioSequence({
        transformer_id: selectedAssetId,
        scenario_type: preset.id === 'normal' ? 'verified_normal' : 'thermal_stress',
        base_temperature: payload.temperature,
        base_current: payload.current,
        base_voltage: payload.voltage,
        base_humidity: 58,
        base_vibration: payload.vibration,
      }).catch(() => null);
    }
    setFeedback(`Applied "${preset.title}" to ${selectedAssetId}`);
    setTimeout(() => setFeedback(''), 3000);
  };

  const handleApplyManual = async (e) => {
    e.preventDefault();
    const t = Number(form.temperature);
    const v = Number(form.vibration);
    const c = Number(form.current);
    const volt = Number(form.voltage);
    const errEst = Number(Math.max(0.09, (t - 28) * 0.0068 + v * 0.025).toFixed(4));
    const stressEst = Number(Math.min(1, Math.max(0.1, (t - 26) / 52)).toFixed(2));
    applySimulationOverride(selectedAssetId, {
      temperature: t,
      vibration: v,
      current: c,
      voltage: volt,
      reconstructionError: errEst,
      thermalStressIndex: stressEst,
    });
    if (!sampleMode && selectedAsset.type === 'Transformer') {
      await api.injectSimulationData({
        transformer_id: selectedAssetId,
        temperature: t,
        current: c,
        voltage: volt,
        humidity: 56,
        vibration: v,
      }).catch(() => null);
    }
    setFeedback(`Injected manual telemetry into ${selectedAssetId}`);
    setTimeout(() => setFeedback(''), 3000);
  };

  const handleCsvUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!sampleMode) {
      await api.uploadSimulationCsv(file).catch(() => null);
    }
    setFeedback(`Loaded sequence from ${file.name}`);
    setTimeout(() => setFeedback(''), 3000);
  };

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Demo"
        titleAccent="Conditions"
        subtitle={`Inject synthetic fault scenarios & inspect 3D and AI response · ${selectedAssetId}`}
        onMenuClick={onMenuClick}
        rightContent={
          <div className="flex items-center gap-2">
            {assets.slice(0, 3).map((a) => (
              <button
                key={a.id}
                onClick={() => handleSelectAsset(a.id)}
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

      {feedback && (
        <div className="gg-card-glow-green px-4 py-3 flex items-center justify-between gap-3 text-[12.5px]">
          <span className="inline-flex items-center gap-2 text-[#6FCF97]">
            <Check className="w-4 h-4" />
            {feedback}
          </span>
          <button
            onClick={() => navigate('/live-monitoring')}
            className="text-[#C8A6DC] hover:underline cursor-pointer"
          >
            Inspect in 3D Live Monitoring →
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Preset Scenarios (7 cols) */}
        <div className="lg:col-span-7 gg-card p-5 space-y-4">
          <h3 className="text-[14.5px] font-medium text-[#E9E4F0]">Condition presets</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            {PRESET_SCENARIOS.map((preset) => {
              const isSelected = activeScenario === preset.id;
              return (
                <div
                  key={preset.id}
                  className={`rounded-2xl p-4 border transition-all flex flex-col justify-between gap-4 ${
                    isSelected
                      ? 'bg-[#191321] border-[#C8A6DC]/40'
                      : 'bg-[#141118] border-white/[0.08] hover:border-white/20'
                  }`}
                >
                  <div>
                    <p className="text-[13.5px] font-medium text-white">{preset.title}</p>
                    <p className="text-[11.5px] text-[#8E8999] mt-1 leading-relaxed">
                      {preset.desc}
                    </p>
                  </div>
                  <button
                    onClick={() => runPreset(preset)}
                    className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-full text-[12px] gg-pill-outline cursor-pointer"
                  >
                    <Play className="w-3 h-3" />
                    Apply to {selectedAssetId}
                  </button>
                </div>
              );
            })}
          </div>

          {/* CSV Sequence Upload */}
          <div className="gg-card-inner p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <p className="text-[13px] font-medium text-white">Upload 96-step CSV telemetry</p>
              <p className="text-[11.5px] text-[#8E8999]">
                Replay recorded transformer or motor sequences against the autoencoder
              </p>
            </div>
            <label className="inline-flex items-center gap-2 px-4 py-2 rounded-full text-[12px] gg-pill-outline cursor-pointer shrink-0">
              <Upload className="w-3.5 h-3.5" />
              Choose CSV
              <input type="file" accept=".csv" onChange={handleCsvUpload} className="hidden" />
            </label>
          </div>
        </div>

        {/* Manual Parameter Override (5 cols) */}
        <div className="lg:col-span-5 gg-card-glow-plum p-5 flex flex-col justify-between">
          <div>
            <h3 className="text-[14.5px] font-medium text-[#E9E4F0] mb-1">
              Manual telemetry override
            </h3>
            <p className="text-[12px] text-[#8E8999] mb-4">
              Tune values directly to watch 3D heatmaps, risk %, and anomaly detection react.
            </p>

            <form onSubmit={handleApplyManual} className="space-y-3.5">
              <div>
                <div className="flex justify-between text-[12px] mb-1">
                  <span className="text-[#A6A0B2]">{selectedAsset.tempLabel}</span>
                  <span className="text-white font-medium tabular-nums">{form.temperature} °C</span>
                </div>
                <input
                  type="range"
                  min="20"
                  max="95"
                  step="0.5"
                  value={form.temperature}
                  onChange={(e) => setForm({ ...form, temperature: Number(e.target.value) })}
                  className="w-full accent-[#C8A6DC]"
                />
              </div>

              <div>
                <div className="flex justify-between text-[12px] mb-1">
                  <span className="text-[#A6A0B2]">Vibration</span>
                  <span className="text-white font-medium tabular-nums">{form.vibration} mm/s</span>
                </div>
                <input
                  type="range"
                  min="0.1"
                  max="5.0"
                  step="0.05"
                  value={form.vibration}
                  onChange={(e) => setForm({ ...form, vibration: Number(e.target.value) })}
                  className="w-full accent-[#C8A6DC]"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11.5px] text-[#8E8999] mb-1">Current (A)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={form.current}
                    onChange={(e) => setForm({ ...form, current: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl bg-[#0B080E] border border-white/12 text-[12.5px] text-white"
                  />
                </div>
                <div>
                  <label className="block text-[11.5px] text-[#8E8999] mb-1">Voltage (V)</label>
                  <input
                    type="number"
                    step="0.1"
                    value={form.voltage}
                    onChange={(e) => setForm({ ...form, voltage: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl bg-[#0B080E] border border-white/12 text-[12.5px] text-white"
                  />
                </div>
              </div>

              <button
                type="submit"
                className="w-full py-2.5 px-4 rounded-full text-[12.5px] gg-btn-primary mt-2 cursor-pointer"
              >
                Inject telemetry & update 3D twin
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}
