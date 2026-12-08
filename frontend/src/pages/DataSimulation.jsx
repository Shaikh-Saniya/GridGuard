import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check, Play, Upload } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import ReplayControlPanel from '../components/ReplayControlPanel';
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
  const [backendResult, setBackendResult] = useState(null);
  const [simulationError, setSimulationError] = useState('');
  const [simulationLoading, setSimulationLoading] = useState(false);
  const liveTransformerSimulation = !sampleMode && selectedAsset.type === 'Transformer';
  const backendMl = backendResult?.response?.ml_result;
  const backendHasClassification = typeof backendMl?.is_anomaly === 'boolean';

  const handleSelectAsset = (id) => {
    setSelectedAssetId(id);
    setBackendResult(null);
    setSimulationError('');
    setFeedback('');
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

    if (liveTransformerSimulation) {
      const backendScenario = {
        normal: 'normal',
        heatwave: 'thermal_stress',
        overload: 'electrical_anomaly',
      }[preset.id];
      setBackendResult(null);
      setSimulationError('');
      setFeedback('');
      if (!backendScenario) {
        setSimulationError('The backend does not provide a Transformer vibration-only preset. Use manual telemetry or upload a CSV sequence instead.');
        return;
      }

      setSimulationLoading(true);
      try {
        const response = await api.runScenarioSequence({
          transformer_id: selectedAssetId,
          scenario_type: backendScenario,
          base_temperature: payload.temperature,
          base_current: payload.current,
          base_voltage: payload.voltage,
          base_humidity: 58,
          base_vibration: payload.vibration,
        });
        setBackendResult({ response, scenarioType: backendScenario, transformerId: selectedAssetId });
        setFeedback(`Backend evaluated "${preset.title}" for ${selectedAssetId}`);
        window.dispatchEvent(new CustomEvent('gridguard:simulation-result', {
          detail: {
            transformerId: selectedAssetId,
            temperature: payload.temperature,
            current: payload.current,
            voltage: payload.voltage,
            healthScore: response.ml_result?.health_score ?? null,
            healthStatus: response.ml_result?.status ?? null,
            thermalStressIndex: response.thermal_stress_index
              ?? response.ml_result?.thermal_stress_index
              ?? null,
          },
        }));
      } catch (err) {
        setSimulationError(err.message || 'Backend scenario evaluation failed.');
      } finally {
        setSimulationLoading(false);
      }
      return;
    }

    applySimulationOverride(selectedAssetId, payload);
    setBackendResult(null);
    setSimulationError('');
    setFeedback(`Applied "${preset.title}" to ${selectedAssetId}`);
    setTimeout(() => setFeedback(''), 3000);
  };

  const handleApplyManual = async (e) => {
    e.preventDefault();
    const t = Number(form.temperature);
    const v = Number(form.vibration);
    const c = Number(form.current);
    const volt = Number(form.voltage);

    if (liveTransformerSimulation) {
      setBackendResult(null);
      setSimulationError('');
      setFeedback('');
      setSimulationLoading(true);
      try {
        const response = await api.injectSimulationData({
          transformer_id: selectedAssetId,
          temperature: t,
          current: c,
          voltage: volt,
          humidity: selectedAsset.humidity ?? 56,
          vibration: v,
        });
        setBackendResult({ response, scenarioType: 'manual', transformerId: selectedAssetId });
        setFeedback(`Backend evaluated manual telemetry for ${selectedAssetId}`);
        window.dispatchEvent(new CustomEvent('gridguard:simulation-result', {
          detail: {
            transformerId: selectedAssetId,
            temperature: t,
            current: c,
            voltage: volt,
            healthScore: response.ml_result?.health_score ?? null,
            healthStatus: response.ml_result?.status ?? null,
            thermalStressIndex: response.thermal_stress_index
              ?? response.ml_result?.thermal_stress_index
              ?? null,
          },
        }));
      } catch (err) {
        setSimulationError(err.message || 'Backend telemetry injection failed.');
      } finally {
        setSimulationLoading(false);
      }
      return;
    }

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
    setBackendResult(null);
    setSimulationError('');
    setFeedback(`Injected manual telemetry into ${selectedAssetId}`);
    setTimeout(() => setFeedback(''), 3000);
  };

  const handleCsvUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = '';
    setBackendResult(null);
    setSimulationError('');
    setFeedback('');

    if (!liveTransformerSimulation) {
      setSimulationError('CSV inference is available for Transformers in Live API mode. Switch modes or select a Transformer.');
      return;
    }

    setSimulationLoading(true);
    try {
      const response = await api.uploadSimulationCsv(file);
      setBackendResult({ response, scenarioType: 'csv', transformerId: selectedAssetId, filename: file.name });
      setFeedback(`Backend evaluated the CSV sequence "${file.name}"`);
      window.dispatchEvent(new CustomEvent('gridguard:simulation-result', {
        detail: {
          transformerId: selectedAssetId,
          temperature: response.ml_result?.raw_features?.temperature ?? null,
          current: response.ml_result?.raw_features?.current ?? null,
          voltage: response.ml_result?.raw_features?.voltage ?? null,
          healthScore: response.ml_result?.health_score ?? null,
          healthStatus: response.ml_result?.status ?? null,
          thermalStressIndex: response.thermal_stress_index
            ?? response.ml_result?.thermal_stress_index
            ?? null,
        },
      }));
    } catch (err) {
      setSimulationError(err.message || 'Backend CSV evaluation failed.');
    } finally {
      setSimulationLoading(false);
    }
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
                disabled={simulationLoading}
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

      {sampleMode && selectedAsset.type === 'Transformer' && (
        <div role="status" className="gg-card-inner px-4 py-3 text-[12px] text-[#D8C6E8]">
          Sample mode is active: presets update the local demo only. Switch to Live API mode in the top bar to run backend inference.
        </div>
      )}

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

      {selectedAsset.type === 'Transformer' && <ReplayControlPanel />}

      {simulationError && (
        <div role="alert" className="rounded-xl border border-red-500/40 bg-red-950/30 px-4 py-3 text-[12px] text-red-200">
          Simulation failed: {simulationError}
        </div>
      )}

      {simulationLoading && (
        <div role="status" className="rounded-xl border border-purple-500/30 bg-purple-950/20 px-4 py-3 text-[12px] text-purple-200">
          Waiting for the backend simulation response...
        </div>
      )}

      {!sampleMode && selectedAsset.type === 'Transformer'
        && backendResult?.transformerId === selectedAssetId && (
        <section className="gg-card-glow-plum p-5 space-y-4" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-3">
            <div>
              <h3 className="text-[14px] font-semibold text-white">Backend simulation result</h3>
              <p className="mt-1 text-[11px] text-[#A6A0B2]">
                {backendResult.response.data_mode || 'Transformer simulation'} · {backendResult.response.observation_count ?? '--'} / {backendResult.response.required_count ?? 96} observations
              </p>
            </div>
            <span className={`rounded-full px-3 py-1 text-[11px] font-bold ${
              backendMl?.is_anomaly === true
                ? 'bg-red-500/20 text-red-300'
                : backendMl?.is_anomaly === false
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'bg-slate-500/20 text-slate-300'
            }`}>
              {backendMl?.status
                || (backendMl?.is_anomaly === true
                  ? 'ANOMALY DETECTED'
                  : backendMl?.is_anomaly === false
                    ? 'NORMAL'
                    : 'CLASSIFICATION UNAVAILABLE')}
            </span>
          </div>

          {backendResult.scenarioType === 'normal' && backendMl?.is_anomaly === true && (
            <div role="alert" className="rounded-lg border border-amber-500/40 bg-amber-950/25 p-3 text-[12px] text-amber-100">
              The backend classified the nominal scenario as anomalous. The result is shown as returned; this frontend does not override the model classification.
            </div>
          )}

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
            {[
              ['Reconstruction error', backendMl?.reconstruction_error],
              ['Threshold', backendMl?.threshold],
              ['Health score', backendMl?.health_score],
              ['Risk category', backendMl?.risk_category],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border border-white/10 bg-black/20 p-3">
                <p className="text-[10px] text-[#A6A0B2]">{label}</p>
                <p className="mt-1 text-[15px] font-semibold text-white">
                  {value == null ? '--' : `${value}${label === 'Health score' ? '%' : ''}`}
                </p>
              </div>
            ))}
          </div>

          <p className="text-[11px] text-[#A6A0B2]">
            Inference source: {backendMl?.model_type
              || backendMl?.ml_mode
              || 'Backend inference'}
          </p>
          {(backendMl?.explanation || backendResult.response.notice) && (
            <p className="rounded-lg border border-white/10 bg-black/20 p-3 text-[12px] text-[#D4CEDD]">
              {backendMl?.explanation || backendResult.response.notice}
            </p>
          )}
          {!backendHasClassification && (
            <p role="status" className="text-[11px] text-amber-200">
              The backend response did not include a classification. No normal/anomaly status is inferred by the frontend.
            </p>
          )}
        </section>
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
                    disabled={simulationLoading}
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
              <input type="file" accept=".csv" onChange={handleCsvUpload} disabled={simulationLoading} className="hidden" />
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
                disabled={simulationLoading}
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
