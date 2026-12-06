import React, { useEffect, useState } from 'react';
import { Pause, Play, RotateCcw, Square } from 'lucide-react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useMotor } from '../../context/MotorContext';
import { StatusBadge } from '../../components/StatusBadge';
import { motorApi } from '../../services/motorApi';
import type { MotorSimulationScenarioMeta } from '../../types/motor';

const SPEEDS = [1, 2, 5, 10, 20];

export const MotorSimulationPage: React.FC = () => {
  const {
    motorId,
    source,
    setSource,
    latestReading,
    latestFeature,
    health,
    rules,
    runtime,
    transitions,
    alerts,
    historyPoints,
    refreshAll,
  } = useMotor();

  const [scenarios, setScenarios] = useState<MotorSimulationScenarioMeta[]>([]);
  const [selectedScenario, setSelectedScenario] = useState<string>('NORMAL');
  const [durationS, setDurationS] = useState<number>(180);
  const [speed, setSpeed] = useState<number>(5);
  const [paramOverrides, setParamOverrides] = useState<Record<string, number>>({});
  const [activeSim, setActiveSim] = useState<Record<string, any> | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  useEffect(() => {
    setSource('SIMULATION');
  }, [setSource]);

  useEffect(() => {
    motorApi.listSimulationScenarios().then((list) => {
      setScenarios(list);
      if (list.length > 0) {
        setParamOverrides(list[0].default_params || {});
      }
    }).catch(() => {});
  }, []);

  useEffect(() => {
    const meta = scenarios.find((s) => s.scenario === selectedScenario);
    if (meta) {
      setParamOverrides({ ...(meta.default_params || {}) });
    }
  }, [selectedScenario, scenarios]);

  useEffect(() => {
    const pollActive = () => {
      motorApi.getActiveSimulations(motorId).then((list) => {
        setActiveSim(list[0] || null);
      }).catch(() => {});
    };
    pollActive();
    const id = window.setInterval(pollActive, 1500);
    return () => window.clearInterval(id);
  }, [motorId]);

  const selectedMeta = scenarios.find((s) => s.scenario === selectedScenario);

  const handleStart = async () => {
    setActionErr(null);
    try {
      setSource('SIMULATION');
      const res = await motorApi.startSimulation({
        scenario: selectedScenario,
        motor_id: motorId,
        duration_s: durationS,
        speed_multiplier: speed,
        params: paramOverrides,
      });
      setActiveSim({ sim_run_id: res.sim_run_id, status: 'running', scenario: selectedScenario, speed_multiplier: speed });
      await refreshAll();
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : 'Failed to start simulation');
    }
  };

  const handlePause = async () => {
    if (!activeSim?.sim_run_id) return;
    const res = await motorApi.pauseSimulation(activeSim.sim_run_id);
    setActiveSim(res);
  };

  const handleResume = async () => {
    if (!activeSim?.sim_run_id) return;
    const res = await motorApi.resumeSimulation(activeSim.sim_run_id);
    setActiveSim(res);
  };

  const handleStop = async () => {
    if (!activeSim?.sim_run_id) return;
    await motorApi.stopSimulation(activeSim.sim_run_id);
    setActiveSim(null);
  };

  const handleReset = async () => {
    await motorApi.resetSimulation(motorId);
    setActiveSim(null);
    await refreshAll();
  };

  const handleSpeedChange = async (nextSpeed: number) => {
    setSpeed(nextSpeed);
    if (activeSim?.sim_run_id && activeSim?.status !== 'completed' && activeSim?.status !== 'stopped') {
      const res = await motorApi.setSimulationSpeed(activeSim.sim_run_id, nextSpeed);
      setActiveSim(res);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-white">Motor Simulation Laboratory</h1>
          <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
            Execute the 6 documented synthetic motor scenarios isolated in source SIMULATION — never contaminating LIVE state.
          </p>
        </div>
        <StatusBadge label="SIMULATION · SYNTHETIC" />
      </div>

      {actionErr && (
        <div className="p-3 rounded bg-red-500/15 border border-red-500/35 text-red-200 text-[12px]">
          {actionErr}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Scenario selector */}
        <div className="lg:col-span-5 eng-panel p-4 space-y-2.5">
          <h2 className="text-[14px] font-medium text-white">6 Documented Motor Scenarios</h2>
          <div className="space-y-1.5">
            {scenarios.map((sc) => (
              <button
                key={sc.scenario}
                onClick={() => setSelectedScenario(sc.scenario)}
                className={`w-full text-left p-2.5 rounded border cursor-pointer transition-colors ${
                  selectedScenario === sc.scenario
                    ? 'bg-[#1c2533] border-teal-500/50'
                    : 'bg-[#11151c] border-[#242b38] hover:border-[#394357]'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12.5px] font-semibold text-white mono-num">{sc.scenario}</span>
                  <StatusBadge label="SYNTHETIC" />
                </div>
                <div className="text-[11px] text-[#98a2b3] mt-1">{sc.description}</div>
              </button>
            ))}
          </div>
        </div>

        {/* Controls & Parameters */}
        <div className="lg:col-span-7 eng-panel p-4 flex flex-col justify-between space-y-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-[15px] font-semibold text-white">{selectedScenario}</div>
              {activeSim && <StatusBadge label={String(activeSim.status || 'running').toUpperCase()} />}
            </div>
            {selectedMeta && (
              <p className="text-[12px] text-[#98a2b3]">
                {selectedMeta.description} · Expected rules: {selectedMeta.expected_rules.join(', ') || 'None (Normal)'}
              </p>
            )}

            {/* Configurable Parameters */}
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
              <div>
                <label className="block text-[11px] text-[#98a2b3] mb-1">Duration (s)</label>
                <input
                  type="number"
                  min={10}
                  max={3600}
                  value={durationS}
                  onChange={(e) => setDurationS(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-[12px] text-white mono-num"
                />
              </div>
              {Object.entries(paramOverrides).map(([k, v]) => (
                <div key={k}>
                  <label className="block text-[11px] text-[#98a2b3] mb-1">{k}</label>
                  <input
                    type="number"
                    step="0.5"
                    value={v}
                    onChange={(e) => setParamOverrides((prev) => ({ ...prev, [k]: Number(e.target.value) }))}
                    className="w-full px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-[12px] text-white mono-num"
                  />
                </div>
              ))}
            </div>

            {/* Playback buttons */}
            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={() => void handleStart()}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded bg-teal-500 text-slate-950 font-medium text-[12.5px] hover:bg-teal-400 cursor-pointer"
                >
                  <Play className="w-3.5 h-3.5" />
                  Start
                </button>
                {activeSim?.status === 'running' ? (
                  <button
                    onClick={() => void handlePause()}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#394357] text-slate-200 text-[12.5px] cursor-pointer"
                  >
                    <Pause className="w-3.5 h-3.5" />
                    Pause
                  </button>
                ) : (
                  <button
                    onClick={() => void handleResume()}
                    disabled={activeSim?.status !== 'paused'}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#394357] text-slate-200 text-[12.5px] disabled:opacity-40 cursor-pointer"
                  >
                    <Play className="w-3.5 h-3.5" />
                    Resume
                  </button>
                )}
                <button
                  onClick={() => void handleStop()}
                  disabled={!activeSim}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#394357] text-slate-200 text-[12.5px] disabled:opacity-40 cursor-pointer"
                >
                  <Square className="w-3.5 h-3.5" />
                  Stop
                </button>
                <button
                  onClick={() => void handleReset()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#394357] text-slate-200 text-[12.5px] cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  Reset
                </button>
              </div>

              <div className="flex items-center gap-1">
                <span className="text-[11.5px] text-[#98a2b3] mr-1">Speed:</span>
                {SPEEDS.map((sp) => (
                  <button
                    key={sp}
                    onClick={() => void handleSpeedChange(sp)}
                    className={`px-2 py-1 rounded text-[11.5px] mono-num border cursor-pointer ${
                      speed === sp
                        ? 'bg-teal-500/20 border-teal-500/50 text-teal-200'
                        : 'bg-[#11151c] border-[#282f3d] text-[#98a2b3] hover:text-white'
                    }`}
                  >
                    {sp}x
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Live Readout Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-[12px]">
            <div className="eng-subpanel p-2.5">
              <div className="text-[#98a2b3] text-[11px]">State</div>
              <div className="mt-1"><StatusBadge label={runtime?.motor_state || 'OFF'} /></div>
            </div>
            <div className="eng-subpanel p-2.5">
              <div className="text-[#98a2b3] text-[11px]">Health</div>
              <div className="mono-num text-white font-semibold mt-1">
                {health ? `${health.score.toFixed(1)} (${health.band})` : '--'}
              </div>
            </div>
            <div className="eng-subpanel p-2.5">
              <div className="text-[#98a2b3] text-[11px]">Motor / Ambient</div>
              <div className="mono-num text-amber-300 font-semibold mt-1">
                {latestFeature?.t_motor?.toFixed(1) ?? latestReading?.t_motor?.toFixed(1) ?? '--'} /{' '}
                {latestFeature?.t_amb?.toFixed(1) ?? latestReading?.t_amb?.toFixed(1) ?? '--'} °C
              </div>
            </div>
            <div className="eng-subpanel p-2.5">
              <div className="text-[#98a2b3] text-[11px]">Current / Tau</div>
              <div className="mono-num text-cyan-300 font-semibold mt-1">
                {latestFeature?.current_mA?.toFixed(0) ?? '--'} mA ·{' '}
                {latestFeature?.tau_s ? `${latestFeature.tau_s.toFixed(0)}s` : '--'}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Charts */}
      <div className="eng-panel p-4">
        <h2 className="text-[14px] font-medium text-white mb-3">
          Simulation Telemetry Chart ({source})
        </h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={historyPoints}>
              <CartesianGrid stroke="#252c38" strokeDasharray="3 3" />
              <XAxis dataKey="timeLabel" stroke="#98a2b3" fontSize={11} />
              <YAxis stroke="#98a2b3" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: '#12161e', border: '1px solid #394357', fontSize: 12 }} />
              <Legend />
              <Line type="monotone" dataKey="t_motor" name="Casing °C" stroke="#f59e0b" dot={false} strokeWidth={2} />
              <Line type="monotone" dataKey="t_amb" name="Ambient °C" stroke="#60a5fa" dot={false} />
              <Line type="monotone" dataKey="residual_K" name="Residual K" stroke="#2dd4bf" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Rules, Transitions, and Alerts Timelines */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-2.5">Rule Activations</h2>
          <div className="space-y-1.5 text-[12px]">
            {rules.map((r) => (
              <div key={r.rule_id} className="eng-subpanel p-2 flex items-center justify-between">
                <span className="text-white">{r.rule_id}: {r.reason}</span>
                <StatusBadge label={r.level || r.status} />
              </div>
            ))}
          </div>
        </div>
        <div className="eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-2.5">State Timeline</h2>
          <div className="max-h-56 overflow-y-auto space-y-1.5 text-[12px]">
            {transitions.map((t) => (
              <div key={t.id} className="eng-subpanel p-2">
                <div className="text-white">{t.from_state} → {t.to_state}</div>
                <div className="text-[11px] text-[#98a2b3] mono-num">{t.ts.slice(11, 19)} · {t.reason}</div>
              </div>
            ))}
          </div>
        </div>
        <div className="eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-2.5">Simulation Alerts</h2>
          <div className="max-h-56 overflow-y-auto space-y-1.5 text-[12px]">
            {alerts.slice(0, 10).map((al) => (
              <div key={al.id} className="eng-subpanel p-2 flex items-center justify-between">
                <span className="text-slate-200 truncate mr-2">{al.rule_id}: {al.reason}</span>
                <StatusBadge label={al.severity} />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
