import React, { useMemo, useState } from 'react';
import Header from '../../components/layout/Header';
import Motor3DView from '../../components/visualization/Motor3DView';
import { motorApi } from '../../services/motor_api';
import useMotorLive from '../../hooks/useMotorLiveData';
import { formatMotorTimestamp } from '../../utils/motorTime';
import {
  formatMotorNumber,
  getMotorAnomalyStatus,
  getMotorSensorDisplay,
  hasCompleteMotorValidity,
  isMotorHealthUsable,
} from '../../utils/motorReadings';

const sourceStyles = {
  LIVE: 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300',
  DUMMY: 'bg-amber-500/15 border-amber-500/40 text-amber-300',
  RECORDED: 'bg-blue-500/15 border-blue-500/40 text-blue-300',
  REPLAY: 'bg-purple-500/15 border-purple-500/40 text-purple-300',
  SIMULATION: 'bg-purple-500/15 border-purple-500/40 text-purple-300',
};

const ruleNames = ['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7'];
const EMPTY_RULES = [];

export default function MotorMonitor({ onMenuClick }) {
  const [source, setSource] = useState('LIVE');
  const [motorId] = useState('motor-A');
  const [scenario, setScenario] = useState('NORMAL');
  const [activeRunId, setActiveRunId] = useState(null);
  const [speed, setSpeed] = useState(1);
  const [error, setError] = useState(null);
  const { reading: liveReading, status, lastUpdatedAt, pendingUpdate, isSimulationOrReplay, monitoringFailedSensor, monitoringOk } = useMotorLive(motorId, source);
  const reading = liveReading;
  const health = reading?.health;
  const dq = reading?.data_quality;
  const rules = status === 'live' && Array.isArray(reading?.rules) ? reading.rules : EMPTY_RULES;
  const protectiveTrip = reading?.protective_trip;
  const features = reading?.features;
  const lastReceived = reading?.timestamp || null;
  const stale = status !== 'live';
  const healthUsable = isMotorHealthUsable(reading, status, source);
  const healthScore = healthUsable
    ? formatMotorNumber(health.score)
    : stale && reading ? 'STALE' : 'UNAVAILABLE';
  const motorState = stale ? 'UNAVAILABLE' : reading?.state ?? 'UNKNOWN';
  const highestSeverity = stale || health?.status === 'PROVISIONAL' || health?.status === 'TRIPPED'
    ? 'Unavailable'
    : health?.highest_active_severity || (health?.status === 'OK' ? 'None reported' : 'Unavailable');
  const anomalyStatus = getMotorAnomalyStatus(reading, rules);
  const healthSummary = stale
    ? 'STALE / UNAVAILABLE'
    : !health
      ? 'UNAVAILABLE'
      : health.provisional || health.status === 'PROVISIONAL' || !hasCompleteMotorValidity(reading)
        ? 'PROVISIONAL · INCOMPLETE INPUTS'
        : health.band || health.status || 'Unavailable';

  const ruleMap = useMemo(() => {
    const map = {};
    rules.forEach((rule) => { map[rule.rule_id] = rule; });
    return map;
  }, [rules]);

  const startScenario = async () => {
    try {
      if (activeRunId) {
        await motorApi.stopSimulation(activeRunId).catch(() => null);
      }
      const run = await motorApi.startSimulation({
        motor_id: motorId,
        scenario,
        speed_multiplier: speed,
      });
      setActiveRunId(run.sim_run_id);
      setSource('SIMULATION');
      setError(null);
    } catch (err) {
      setError(err.message || 'Could not start motor simulation');
    }
  };

  const stopScenario = async () => {
    if (!activeRunId) return;
    try {
      await motorApi.stopSimulation(activeRunId);
      setActiveRunId(null);
      setError(null);
    } catch (err) {
      setError(err.message || 'Could not stop motor simulation');
    }
  };

  return (
    <div className="space-y-6">
      {isSimulationOrReplay && (
        <div className="gg-card border-amber-500/40 bg-amber-950/20 p-3 flex items-center justify-between">
          <p className="text-sm font-semibold text-amber-200">SIMULATION: NOT LIVE DATA — {source}</p>
          <span className="gg-pill-outline rounded-full px-3 py-1 text-[10px] text-amber-300">Source: {source}</span>
        </div>
      )}
      <div className={`sticky top-0 z-20 border rounded-lg px-4 py-2 text-sm font-bold ${sourceStyles[source]}`}>
        <div className="flex items-center justify-between">
          <span>{reading?.is_demo ? 'DEMO VALUES · waiting for first reading' : pendingUpdate ? `${source} · UPDATE PENDING` : `${source} · ${stale ? (reading ? 'STALE' : 'UNAVAILABLE') : 'RECEIVING'}`}</span>
          {source === 'DUMMY' && <span className="text-[11px]">Hardware not connected</span>}
          <span className="text-[11px]">Latest record: {formatMotorTimestamp(lastReceived)}</span>
          <span className="text-[11px]">Last successful update: {formatMotorTimestamp(lastUpdatedAt)}</span>
        </div>
      </div>
      {!monitoringOk && monitoringFailedSensor && (
        <div className="gg-card border-amber-500/40 bg-amber-950/20 p-2 flex items-center gap-2">
          <span className="text-xs text-amber-200">MONITORING: {monitoringFailedSensor} unavailable</span>
        </div>
      )}

      <Header title="Motor Monitor" subtitle={`Motor ${motorId} predictive maintenance`} onMenuClick={onMenuClick} />

      {error && (
        <div className="gridguard-card p-4 border-l-4 border-red-500 text-red-300">{error}</div>
      )}

      {(stale || reading?.is_demo) && (
        <div className="gridguard-card p-3 text-sm text-amber-200">
          {reading?.is_demo
            ? 'Numeric demo values are placeholders until the first backend reading arrives.'
            : `Telemetry is ${status}; previous numerical readings remain displayed.`}
        </div>
      )}
      <Motor3DView
        assetId={motorId}
        temperature={reading?.t_motor ?? null}
        vibration={features?.vibration_rate_per_min ?? null}
        current={reading?.current_mA == null ? null : reading.current_mA / 1000}
        voltage={reading?.voltage_V ?? null}
        humidity={reading?.humidity ?? null}
        motorState={motorState}
        status={highestSeverity}
      />

      <section className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">State</p>
          <p className="mt-2 text-xl font-bold text-white">{motorState}</p>
        </div>
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">Health score</p>
          <p className="mt-2 text-3xl font-black text-white">{healthScore}</p>
          <p className="text-xs text-slate-300">{healthUsable ? health?.band || health?.status || 'Unavailable' : healthSummary}</p>
          {health?.provisional && <p className="text-xs text-amber-400 mt-1">PROVISIONAL</p>}
        </div>
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">Data Quality</p>
          <p className="mt-2 text-3xl font-black text-white">          {dq?.score ?? '--'}</p>
          <p className="text-xs text-slate-300">
            {dq ? `${dq.valid_sensors ?? '--'}/${dq.total_sensors ?? '--'}` : '--/--'} valid sensors
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Accepted: {reading?.accepted == null ? 'Unavailable' : String(reading.accepted)}
            {' · '}Alarm: {reading?.alarm == null ? 'Unavailable' : String(reading.alarm)}
          </p>
        </div>
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">Highest severity</p>
          <p className={`mt-2 text-xl font-bold ${highestSeverity === 'Critical' ? 'text-red-400' : highestSeverity === 'Warning' ? 'text-amber-400' : highestSeverity === 'Normal' ? 'text-emerald-400' : 'text-slate-400'}`}>
            {highestSeverity}
          </p>
        </div>
      </section>

      <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">Backend anomaly status</p>
          <p className={`mt-2 text-xl font-bold ${anomalyStatus === 'Detected' ? 'text-red-400' : anomalyStatus === 'None reported' ? 'text-emerald-400' : 'text-slate-400'}`}>{anomalyStatus}</p>
          <p className="mt-1 text-xs text-slate-400">
            {rules.filter((rule) => rule.status === 'TRIGGERED').map((rule) => rule.rule_id).join(', ')
              || (rules.length ? 'No triggered rules reported' : 'No current backend result')}
          </p>
        </div>
        <div className="gridguard-card p-4">
          <p className="text-xs text-slate-400">Risk</p>
          <p className="mt-2 text-xl font-bold text-slate-300">Unavailable</p>
          <p className="mt-1 text-xs text-slate-400">No Motor risk value is exposed by the backend.</p>
        </div>
      </section>

      {protectiveTrip?.latched && (
        <div className="gridguard-card p-4 border-l-4 border-red-500 flex items-center justify-between">
          <strong className="text-red-400">PROTECTIVE TRIP · {protectiveTrip.rule || protectiveTrip.reason}</strong>
          <button onClick={() => motorApi.resetProtection(motorId, source)} className="px-3 py-2 rounded-lg bg-red-500/20 text-red-300 text-xs">
            Reset
          </button>
        </div>
      )}

      <section className="gridguard-card p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider">Latest persisted values · {stale ? 'STALE' : source}</h3>
          <span className="text-xs text-slate-400">Reading timestamp: {formatMotorTimestamp(reading?.timestamp)}</span>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[
            { label: 'Ambient', field: 't_amb', validity: 'dht22_temperature', raw: 't_amb', unit: '°C' },
            { label: 'Humidity', field: 'humidity', validity: 'dht22_humidity', raw: 'humidity', unit: '%RH' },
            { label: 'Motor temperature', field: 't_motor', validity: 'ds18b20', raw: 't_motor', unit: '°C' },
            { label: 'Current', field: 'current_mA', validity: 'ina219', channel: 'current_mA', raw: 'current_mA', unit: 'mA' },
            { label: 'Voltage', field: 'voltage_V', validity: 'ina219', channel: 'voltage_V', raw: 'voltage_V', unit: 'V' },
            { label: 'Power', field: 'power_W_derived', validity: 'ina219', raw: 'power_W', unit: 'W' },
            { label: 'Vibration count', field: 'vibration_count', validity: 'sw420', raw: 'vibration_count', unit: 'count', decimals: 0 },
          ].map((field) => {
            const result = getMotorSensorDisplay(reading, field);
            return (
              <div key={field.field} className="p-3 rounded-lg bg-slate-950 border border-slate-800">
                <p className="text-[11px] text-slate-400">{field.label}</p>
                <p className="mt-1 text-lg font-bold text-white">{result.value}</p>
                <p className="mt-1 text-[10px] text-slate-400">{result.status}</p>
              </div>
            );
          })}
          {[
            ['Delta temperature', features?.delta_t, '°C'],
            ['Abnormal cycles', features?.cycle_count_abnormal, ''],
          ].map(([label, value, unit]) => (
            <div key={label} className="p-3 rounded-lg bg-slate-950 border border-slate-800">
              <p className="text-[11px] text-slate-400">{label}</p>
              <p className="mt-1 text-lg font-bold text-white">{value == null ? 'Unavailable' : `${value} ${unit}`}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="gridguard-card p-5">
        <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider">Sensor validity</h3>
        <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {Object.entries(reading?.validity || {}).map(([sensor, result]) => (
            <div key={sensor} className="rounded-lg border border-slate-800 p-3">
              <p className="text-xs font-semibold text-white">{sensor}</p>
              <p className={`mt-1 text-xs ${result.ok ? 'text-emerald-300' : 'text-amber-300'}`}>
                {result.ok ? 'Valid' : 'Invalid'} · {result.reason}
              </p>
            </div>
          ))}
          {(!reading || Object.keys(reading.validity || {}).length === 0) && (
            <p className="text-xs text-slate-500">No validity fields in the current reading.</p>
          )}
        </div>
      </section>

      <details className="gridguard-card p-5">
        <summary className="cursor-pointer text-sm font-bold text-slate-300">
          Complete backend telemetry and feature values
        </summary>
        <pre className="mt-4 max-h-[28rem] overflow-auto rounded-lg border border-violet-400/15 bg-black/50 p-4 text-xs leading-relaxed text-violet-100">
          {JSON.stringify(reading, null, 2)}
        </pre>
      </details>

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
              {reading?.health?.breakdown?.[ruleId] && (
                <p className="mt-2 text-xs text-slate-300">
                  Weight {reading.health.breakdown[ruleId].weight} · multiplier {Number(reading.health.breakdown[ruleId].severity_multiplier ?? 0).toFixed(2)} · deduction {Number(reading.health.breakdown[ruleId].deduction ?? 0).toFixed(2)}
                </p>
              )}
            </article>
          );
        })}
      </section>

      {(source === 'LIVE' || source === 'SIMULATION') && (
        <section className="gridguard-card p-5">
          <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider">Scenario control</h3>
          <div className="mt-4 flex flex-wrap gap-3">
            <select value={scenario} onChange={(e) => setScenario(e.target.value)} className="rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-sm text-white">
              {['NORMAL', 'HIGH_TEMPERATURE', 'VERY_HIGH_TEMPERATURE', 'HIGH_LOAD', 'ABNORMAL_HEATING', 'COOLING_PROBLEM'].map((item) => (
                <option key={item} value={item}>{item}</option>
              ))}
            </select>
            <button onClick={startScenario} disabled={Boolean(activeRunId)} className="px-4 py-2 rounded-lg bg-violet-500/20 text-violet-200 text-sm disabled:opacity-50">Start</button>
            <button onClick={stopScenario} disabled={!activeRunId} className="px-4 py-2 rounded-lg bg-red-500/20 text-red-300 text-sm disabled:opacity-50">Stop</button>
            <label className="text-xs text-slate-400 flex items-center gap-2">
              Speed
              <input type="range" min="0.1" max="10" step="0.1" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} />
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
            <p className="text-xs text-slate-500">Run history is not included in the live reading.</p>
          </div>
        </div>
        <div className="gridguard-card p-5">
          <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider">Alerts</h3>
          <div className="mt-3 space-y-2">
            <p className="text-xs text-slate-500">Alert history is not included in the live reading.</p>
          </div>
        </div>
      </section>
    </div>
  );
}
