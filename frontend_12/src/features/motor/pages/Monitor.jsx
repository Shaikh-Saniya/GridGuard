import React, { useEffect, useMemo, useState } from 'react';
import Header from '../../../components/layout/Header';
import Motor3DView from '../../../components/visualization/Motor3DView';
import { motorApi } from '../services/motorApi';
import { MotorWebSocket } from '../services/motorWebSocket';

const sourceStyles = {
  LIVE: 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300',
  DUMMY: 'bg-amber-500/15 border-amber-500/40 text-amber-300',
  RECORDED: 'bg-blue-500/15 border-blue-500/40 text-blue-300',
  REPLAY: 'bg-purple-500/15 border-purple-500/40 text-purple-300',
  SIMULATION: 'bg-violet-600/20 border-violet-400/50 text-violet-200',
};

const ruleNames = ['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7'];

export default function MotorMonitor() {
  const [source, setSource] = useState('LIVE');
  const [motorId] = useState('motor-A');
  const [latest, setLatest] = useState(null);
  const [health, setHealth] = useState(null);
  const [dq, setDq] = useState(null);
  const [rules, setRules] = useState([]);
  const [state, setState] = useState(null);
  const [runs, setRuns] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [scenario, setScenario] = useState('normal');
  const [activeRunId, setActiveRunId] = useState(null);
  const [speed, setSpeed] = useState('1');
  const [replayingRunId, setReplayingRunId] = useState(null);
  const [error, setError] = useState(null);
  const [simScenario, setSimScenario] = useState('NORMAL');
  const [scenarioName, setScenarioName] = useState('');
  const [simulationScenarios, setSimulationScenarios] = useState([]);

  const refresh = async () => {
    try {
      const [latestData, healthData, dqData, rulesData, stateData, runsData, alertsData] = await Promise.all([
        motorApi.getLatest(motorId, source),
        motorApi.getHealth(motorId, source),
        motorApi.getDataQuality(motorId, source),
        motorApi.getRules(motorId, source),
        motorApi.getState(motorId, source),
        motorApi.getRuns(motorId, source),
        motorApi.getAlerts(motorId, source),
      ]);
      setLatest(latestData);
      setHealth(healthData.latest);
      setDq(dqData);
      setRules(Array.isArray(rulesData) ? rulesData : []);
      setState(stateData);
      setRuns(Array.isArray(runsData) ? runsData : []);
      setAlerts(Array.isArray(alertsData) ? alertsData : []);
      setError(null);
    } catch (err) {
      setError(err.message);
    }
  };

  useEffect(() => {
    refresh();
    motorApi.getSimulationScenarios()
      .then((items) => setSimulationScenarios(Array.isArray(items) ? items : []))
      .catch(() => setSimulationScenarios([]));
    const ws = new MotorWebSocket(motorId, source, (payload) => {
      setSource(payload.source || source);
      if (payload.reading_id) {
        refresh();
      }
    });
    ws.connect();
    const polling = setInterval(refresh, 3000);
    return () => {
      ws.disconnect();
      clearInterval(polling);
    };
  }, [motorId, source]);

  const reading = latest?.reading;
  const feature = latest?.feature;
  const motorState = state?.runtime?.motor_state ?? 'UNKNOWN';
  const highestSeverity = health?.highest_active_severity ?? (health ? 'Normal' : 'Unavailable');

  const ruleMap = useMemo(() => {
    const map = {};
    rules.forEach((rule) => { map[rule.rule_id] = rule; });
    return map;
  }, [rules]);

  const startScenario = async () => {
    if (activeRunId && source === 'SIMULATION') {
      await motorApi.stopSimulation(activeRunId).catch(() => null);
    }
    if (source === 'SIMULATION') {
      const run = await motorApi.startSimulation({
        motor_id: motorId,
        scenario: simScenario,
        speed_multiplier: speed,
        duration_s: 180,
      });
      setSource('SIMULATION');
      setScenarioName(simScenario);
      setActiveRunId(run.sim_run_id);
      return;
    }
    const run = await motorApi.startScenario({
      motor_id: motorId,
      scenario,
      speed_multiplier: speed,
      duration_s: 180,
    });
    setActiveRunId(run.run_id);
  };

  const stopScenario = async () => {
    if (!activeRunId) return;
    if (source === 'SIMULATION') {
      await motorApi.stopSimulation(activeRunId);
    } else {
      await motorApi.stopScenario(activeRunId);
    }
    setActiveRunId(null);
  };

  const replayRun = async (run) => {
    setReplayingRunId(run.run_id);
    setError(null);
    try {
      const replay = await motorApi.replayRun(run.run_id, Number(speed));
      setActiveRunId(replay.replay_run_id);
      setSource('REPLAY');
    } catch (err) {
      setError(err.message);
    } finally {
      setReplayingRunId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className={`sticky top-0 z-20 border rounded-lg px-4 py-2 text-sm font-bold ${sourceStyles[source]}`}>
        <div className="flex items-center justify-between">
          <span>{source}</span>
          {source === 'DUMMY' && <span className="text-[11px]">Hardware not connected</span>}
          {source === 'LIVE' && <span className="text-[11px]">LIVE sensor stream</span>}
          {source === 'SIMULATION' && <span className="text-[11px]">Scenario: {scenarioName || simScenario}</span>}
          {source !== 'SIMULATION' && (
            <button
              onClick={() => {
                setSource('SIMULATION');
                setScenarioName(simScenario);
              }}
              className="ml-auto px-3 py-1 rounded-lg border border-violet-400/40 text-violet-200 text-xs"
            >
              Enter Simulation Mode
            </button>
          )}
        </div>
      </div>

      <Header title="Motor Monitor" subtitle={`Motor ${motorId} predictive maintenance`} />

      {error && (
        <div className="gridguard-card p-4 border-l-4 border-red-500 text-red-300">{error}</div>
      )}

      <section className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">State</p>
          <p className="mt-2 text-xl font-bold text-white">{motorState}</p>
        </div>
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">Health score</p>
          <p className="mt-2 text-3xl font-black text-white">{health?.score ?? '--'}</p>
          <p className="text-xs text-slate-300">{health?.band || 'Unavailable'}</p>
          {health?.provisional && <p className="text-xs text-amber-400 mt-1">PROVISIONAL</p>}
        </div>
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">Data Quality</p>
          <p className="mt-2 text-3xl font-black text-white">{dq?.score ?? '--'}</p>
          <p className="text-xs text-slate-300">
            {dq ? `${dq.valid_sensors ?? 0}/${dq.total_sensors ?? 5}` : '--/--'} valid sensors
          </p>
        </div>
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">Highest severity</p>
          <p className={`mt-2 text-xl font-bold ${highestSeverity === 'Critical' ? 'text-red-400' : highestSeverity === 'Warning' ? 'text-amber-400' : highestSeverity === 'Normal' ? 'text-emerald-400' : 'text-slate-400'}`}>
            {highestSeverity}
          </p>
        </div>
      </section>

      {state?.runtime?.protective_trip_latched && (
        <div className="gridguard-card p-4 border-l-4 border-red-500 flex items-center justify-between">
          <div>
            <strong className="text-red-400">PROTECTIVE TRIP</strong>
            <p className="mt-1 text-xs text-slate-400">
              {state.runtime.protective_trip_rule || 'Unknown rule'} · reset requires safe readings for 30 seconds
            </p>
          </div>
          <button
            onClick={async () => {
              try {
                await motorApi.resetProtection(motorId, source);
                await refresh();
              } catch (err) {
                setError(err.message);
              }
            }}
            className="px-3 py-2 rounded-lg bg-red-500/20 text-red-300 text-xs"
          >
            Reset
          </button>
        </div>
      )}

      {reading?.t_motor == null && (
        <div className="gridguard-card p-3 text-sm text-amber-200">
          Telemetry unavailable; the Motor digital twin is shown without live sensor values.
        </div>
      )}
      <Motor3DView
        assetId={motorId}
        temperature={reading?.t_motor ?? null}
        vibration={reading?.vibration_count ?? null}
        current={reading?.current_mA == null ? null : reading.current_mA / 1000}
        voltage={reading?.voltage_V ?? null}
        humidity={reading?.humidity ?? null}
        motorState={motorState}
        status={highestSeverity}
      />

      <section className="gridguard-card p-5">
        <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider mb-4">Live values</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[
            ['Ambient', reading?.t_amb, '°C'],
            ['Humidity', reading?.humidity, '%RH'],
            ['Motor temperature', reading?.t_motor, '°C'],
            ['Current', reading?.current_mA, 'mA'],
            ['Voltage', reading?.voltage_V, 'V'],
            ['Power', reading?.power_W, 'W'],
            ['Vibration count', reading?.vibration_count, '/min'],
            ['Delta temperature', feature?.delta_t, '°C'],
            ['Abnormal cycles', feature?.cycle_count_abnormal, ''],
          ].map(([label, value, unit]) => (
            <div key={label} className="p-3 rounded-lg bg-slate-950 border border-slate-800">
              <p className="text-[11px] text-slate-400">{label}</p>
              <p className="mt-1 text-lg font-bold text-white">{value == null ? '--' : `${value} ${unit}`}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="gridguard-card p-5">
        <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider mb-4">Calculated features</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[
            ['Rise rate', feature?.rise_rate_c_per_min, '°C/min'],
            ['Cooling time constant', feature?.tau_s, 's'],
            ['Expected temperature', feature?.expected_temp_C, '°C'],
            ['Residual', feature?.residual_K, 'K'],
            ['EWMA residual', feature?.ewma_residual_K, 'K'],
            ['CUSUM positive', feature?.cusum_pos, ''],
            ['CUSUM negative', feature?.cusum_neg, ''],
            ['Degree-minutes (window)', feature?.degree_minutes_window, '°C·min'],
            ['Degree-minutes (lifetime)', feature?.degree_minutes_lifetime, '°C·min'],
            ['Vibration rate', feature?.vibration_rate_per_min, '/min'],
          ].map(([label, value, unit]) => (
            <div key={label} className="p-3 rounded-lg bg-slate-950 border border-slate-800">
              <p className="text-[11px] text-slate-400">{label}</p>
              <p className="mt-1 text-lg font-bold text-white">
                {value == null ? '--' : `${Number(value).toFixed(2)} ${unit}`}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        {ruleNames.map((ruleId) => {
          const rule = ruleMap[ruleId];
          const level = rule?.level;
          const border = level === 'Critical'
            ? 'border-red-500/60'
            : level === 'Warning'
              ? 'border-amber-500/60'
              : rule?.status === 'UNAVAILABLE' || rule?.status === 'SKIPPED'
                ? 'border-dashed border-slate-600'
                : 'border-slate-800';
          return (
            <article key={ruleId} className={`gridguard-card p-4 border ${border}`}>
              <div className="flex items-center justify-between">
                <strong className="text-white">{ruleId}</strong>
                <span className="text-xs text-slate-400">{rule?.status || 'UNAVAILABLE'}</span>
              </div>
              <p className="mt-2 text-sm text-slate-300">{rule?.level || '—'}</p>
              <p className="mt-2 text-xs text-slate-400">{rule?.reason || 'No evaluation available'}</p>
            </article>
          );
        })}
      </section>

      {(source === 'DUMMY' || source === 'REPLAY' || source === 'SIMULATION') && (
        <section className="gridguard-card p-5">
          <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider">Scenario control</h3>
          <div className="mt-4 flex flex-wrap gap-3">
            {source === 'SIMULATION' ? (
              <select value={simScenario} onChange={(e) => setSimScenario(e.target.value)} className="rounded-lg bg-slate-950 border border-violet-700/60 px-3 py-2 text-sm text-white">
                {(simulationScenarios.length ? simulationScenarios : [
                  { scenario: 'NORMAL' }, { scenario: 'HIGH_TEMPERATURE' }, { scenario: 'VERY_HIGH_TEMPERATURE' },
                  { scenario: 'HIGH_LOAD' }, { scenario: 'ABNORMAL_HEATING' }, { scenario: 'COOLING_PROBLEM' },
                ]).map((item) => (
                  <option key={item.scenario} value={item.scenario}>{item.scenario}</option>
                ))}
              </select>
            ) : (
              <select value={scenario} onChange={(e) => setScenario(e.target.value)} className="rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-sm text-white">
                {['normal', 'high_ambient', 'high_load', 'restricted_airflow', 'slow_cooling', 'repeated_cycling', 'sensor_unplugged', 'spike', 'flatline'].map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
            )}
            <button onClick={startScenario} className="px-4 py-2 rounded-lg bg-emerald-500/20 text-emerald-300 text-sm">Start</button>
            <button onClick={stopScenario} className="px-4 py-2 rounded-lg bg-red-500/20 text-red-300 text-sm">Stop</button>
            <label className="text-xs text-slate-400 flex items-center gap-2">
              Speed
              <select value={speed} onChange={(e) => setSpeed(e.target.value)} className="rounded-lg bg-slate-950 border border-slate-700 px-2 py-1 text-white">
                {[1, 2, 3, 5, 10].map((value) => <option key={value} value={value}>{value}x</option>)}
              </select>
              {speed}x
            </label>
          </div>
          {activeRunId && <p className="mt-3 text-xs text-slate-400">Run: {activeRunId}</p>}
        </section>
      )}

      <section className="grid md:grid-cols-2 gap-4">
        <div className="gridguard-card p-5">
          <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider">Runs</h3>
          <div className="mt-3 space-y-2">
            {runs.slice(0, 20).map((run) => (
              <div key={run.run_id} className="flex items-center justify-between rounded-lg border border-slate-800 p-3">
                <span className="text-xs text-slate-300">{run.run_id}</span>
                <button
                  type="button"
                  disabled={Boolean(replayingRunId) || run.source === 'REPLAY'}
                  onClick={() => replayRun(run)}
                  className="text-xs text-purple-300 disabled:opacity-50"
                >
                  {replayingRunId === run.run_id ? 'Starting…' : run.source === 'REPLAY' ? 'Replay source' : `Replay ${speed}x`}
                </button>
              </div>
            ))}
            {runs.length === 0 && <p className="text-xs text-slate-500">No motor runs yet.</p>}
          </div>
        </div>
        <div className="gridguard-card p-5">
          <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider">Alerts</h3>
          <div className="mt-3 space-y-2">
            {alerts.slice(0, 20).map((alert) => (
              <div key={alert.id} className="rounded-lg border border-slate-800 p-3">
                <p className="text-xs font-bold text-slate-200">{alert.severity} — {alert.reason_code}</p>
                <p className="text-[11px] text-slate-400">{alert.status} · hits {alert.hit_count}</p>
              </div>
            ))}
            {alerts.length === 0 && <p className="text-xs text-slate-500">No motor alerts.</p>}
          </div>
        </div>
      </section>
    </div>
  );
}
