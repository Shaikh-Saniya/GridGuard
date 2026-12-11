import React, { useState } from 'react';
import { AlertTriangle, Gauge, Thermometer } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import TopBar from '../../components/layout/TopBar';
import { useMotorContext } from '../../context/MotorContext';
import { formatMotorTimestamp } from '../../utils/motorTime';
import {
  formatMotorEngineStatus,
  formatMotorHealthScore,
  formatMotorRuleDisplay,
} from '../../utils/motorFallback';
import {
  formatMotorNumber,
  getMotorAnomalyStatus,
  getMotorSensorDisplay,
  hasCompleteMotorValidity,
} from '../../utils/motorReadings';

const SENSOR_FIELDS = [
  { label: 'DHT22 ambient temperature', field: 't_amb', sensor: 'dht22_temperature', raw: 't_amb', unit: '°C' },
  { label: 'DHT22 humidity', field: 'humidity', sensor: 'dht22_humidity', raw: 'humidity', unit: '%RH' },
  { label: 'DS18B20 motor surface', field: 't_motor', sensor: 'ds18b20', raw: 't_motor', unit: '°C' },
  { label: 'INA219 current', field: 'current_mA', sensor: 'ina219', channel: 'current_mA', raw: 'current_mA', unit: 'mA' },
  { label: 'INA219 voltage', field: 'voltage_V', sensor: 'ina219', channel: 'voltage_V', raw: 'voltage_V', unit: 'V' },
  { label: 'INA219 power', field: 'power_W_derived', sensor: 'ina219', raw: 'power_W', unit: 'W' },
  { label: 'SW-420 vibration count', field: 'vibration_count', sensor: 'sw420', raw: 'vibration_count', unit: 'count', decimals: 0 },
];

export default function MotorHealthPage({ onMenuClick }) {
  const [source, setSource] = useState('LIVE');
  const ctx = useMotorContext();
  const { reading: liveReading, status, lastUpdatedAt, isSimulationOrReplay, monitoringFailedSensor, monitoringOk } = ctx;
  const reading = liveReading;
  const motorEngine = reading?.motor_engine || {};
  const latestHealth = reading?.health || null;
  const dataQuality = reading?.data_quality || null;
  const rules = ctx.rules;
  const engineRules = rules.map((rule) => {
    const fmt = formatMotorRuleDisplay(rule);
    return [
      rule.rule_id,
      {
        state: rule.status === 'TRIGGERED'
          ? rule.level?.toUpperCase()
          : fmt.status,
        value: rule.value,
        threshold: rule.threshold,
        reason: fmt.reason,
      },
    ];
  });
  const partialReasons = [
    ...engineRules
      .filter(([, result]) => result.state === 'NOT_EVALUATED')
      .map(([ruleId, result]) => `${ruleId}: ${result.reason}`),
    ...Object.entries(reading?.validity || {})
      .filter(([, result]) => result?.ok === false)
      .map(([sensor, result]) => `${sensor}: ${result.reason || result.status || 'invalid'}`),
  ];
  const lastReceived = reading?.timestamp || null;
  const stale = source === 'LIVE' && !ctx.isDemo && status !== 'live';
  const healthDisplay = formatMotorHealthScore(reading);
  const engineDisplay = formatMotorEngineStatus(reading, status);
  const healthScore = healthDisplay.text;
  const healthStatus = engineDisplay.text;
  const severity = ctx.isDemo
    ? 'DEMO'
    : stale || latestHealth?.status === 'PROVISIONAL'
      ? 'Unavailable'
      : latestHealth?.highest_active_severity || 'None reported';
  const anomalyStatus = ctx.isDemo
    ? 'DEMO'
    : motorEngine.status
      ? ['ANOMALY', 'CRITICAL'].includes(motorEngine.status)
        ? 'Detected'
        : motorEngine.status === 'MONITORING_UNAVAILABLE' ? 'Unavailable' : 'None reported'
      : getMotorAnomalyStatus(reading, rules);
  const chartData = ctx.healthHistory;
  const triggeredRules = rules.filter((item) => item.status === 'TRIGGERED');
  const breakdown = latestHealth?.breakdown && typeof latestHealth.breakdown === 'object'
    ? Object.entries(latestHealth.breakdown)
    : [];

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Health"
        subtitle={`Backend health, rule outcomes and telemetry quality · ${source}`}
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {isSimulationOrReplay && (
        <div className="gg-card border-amber-500/40 bg-amber-950/20 p-3 flex items-center justify-between">
          <p className="text-sm font-semibold text-amber-200">SIMULATION: NOT LIVE DATA — {source}</p>
          <span className="gg-pill-outline rounded-full px-3 py-1 text-[10px] text-amber-300">Source: {source}</span>
        </div>
      )}
      <div className={`gg-card flex flex-wrap items-center justify-between gap-2 border-l-4 p-4 ${stale ? 'border-amber-500' : 'border-emerald-500'}`}>
        <div>
          <p className="text-sm font-semibold text-white">{stale ? `Telemetry ${status}` : `${source} telemetry receiving`}</p>
          <p className="mt-1 text-xs text-[#8E8999]">Latest {source} record: {formatMotorTimestamp(lastReceived)}</p>
          <p className="mt-1 text-xs text-[#8E8999]">Last successful update: {formatMotorTimestamp(lastUpdatedAt)}</p>
        </div>
        {motorEngine.status && (
          <div className={`gg-card flex flex-wrap items-center justify-between gap-3 border-l-4 p-4 ${
            motorEngine.status === 'NORMAL' ? 'border-emerald-500' :
              motorEngine.status === 'ANOMALY' ? 'border-amber-500' :
                motorEngine.status === 'CRITICAL' ? 'border-red-500' :
                  motorEngine.status === 'TRIPPED' ? 'border-red-500' : 'border-slate-500'
          }`}>
            <div>
              <p className="text-sm font-semibold text-white">Motor engine status: {motorEngine.status}</p>
              {(motorEngine.partial || !motorEngine.monitoring_ok) && (
                <p className="mt-1 text-xs text-amber-200">
                  Partial monitoring: {partialReasons.join('; ') || 'insufficient sensor data'}
                </p>
              )}
            </div>
            <div className="flex gap-2">
              {motorEngine.source === 'SIMULATION' && <span className="rounded-full bg-orange-500/15 px-3 py-1 text-xs text-orange-300">SIMULATION</span>}
              <span className="rounded-full bg-white/5 px-3 py-1 text-xs text-[#B2AABD]">
                Trips: temperature {motorEngine.temp_trip ? 'ON' : 'OFF'} · current {motorEngine.current_trip ? 'ON' : 'OFF'}
              </span>
            </div>
          </div>
        )}
        {!monitoringOk && monitoringFailedSensor && (
          <div className="gg-card border-amber-500/40 bg-amber-950/20 p-2 flex items-center gap-2">
            <span className="text-xs text-amber-200">MONITORING: {monitoringFailedSensor} unavailable</span>
          </div>
        )}
        <div className="flex items-center gap-2">
          <label htmlFor="motor-health-source" className="text-xs text-[#8E8999]">Source</label>
          <select
            id="motor-health-source"
            value={source}
            onChange={(event) => setSource(event.target.value)}
            className="rounded-full border border-white/10 bg-[#17131D] px-3 py-1 text-xs text-white"
          >
            <option value="LIVE">LIVE</option>
            <option value="SIMULATION">SIMULATION</option>
          </select>
        </div>
      </div>

      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <HealthCard icon={Gauge} label="Health score" value={healthScore} detail={healthStatus} tone={healthStatus === 'NORMAL' || healthStatus === 'Healthy' || healthStatus === 'Good' ? 'green' : healthStatus === 'CRITICAL' || healthStatus === 'Critical' || healthStatus === 'Protective trip' ? 'red' : 'amber'} />
        <HealthCard icon={Thermometer} label="Data quality" value={dataQuality?.score == null ? 'Unavailable' : `${dataQuality.score}%`} detail={dataQuality ? `${dataQuality.valid_sensors ?? '--'}/${dataQuality.total_sensors ?? '--'} valid inputs` : 'Unavailable'} tone="violet" />
        <HealthCard icon={AlertTriangle} label="Anomaly status" value={anomalyStatus} detail={triggeredRules.map((item) => item.rule_id).join(', ') || 'Backend result'} tone={anomalyStatus === 'Detected' ? 'red' : anomalyStatus === 'None reported' ? 'green' : 'amber'} />
        <HealthCard icon={AlertTriangle} label="Severity / risk" value={severity} detail="Risk: not provided by backend" tone={severity === 'Critical' ? 'red' : severity === 'Warning' ? 'amber' : 'violet'} />
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-[1.45fr_1fr] gap-4">
        <article className="gg-card p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[12px] text-[#9C96A8]">Persisted backend health history</p>
              <p className="mt-1 text-sm font-medium text-white">Motor-A · {source} source</p>
            </div>
            <span className="gg-pill-outline rounded-full px-3 py-1 text-[10px] text-[#B2AABD]">Backend</span>
          </div>
          <div className="mt-4 h-72">
            {chartData.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData} margin={{ top: 8, right: 12, left: -24, bottom: 0 }}>
                  <defs>
                    <linearGradient id="motorHealthHistory" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#A78BFA" stopOpacity={0.36} />
                      <stop offset="95%" stopColor="#A78BFA" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(255,255,255,.06)" vertical={false} />
                  <XAxis dataKey="time" stroke="#7B7587" fontSize={10} tickLine={false} minTickGap={24} />
                  <YAxis domain={[0, 100]} stroke="#7B7587" fontSize={10} tickLine={false} axisLine={false} />
                  <Tooltip
                    contentStyle={{ background: '#17131D', border: '1px solid rgba(167,139,250,.25)', borderRadius: 10, fontSize: 12 }}
                    formatter={(value, _name, item) => [`${Number(value).toFixed(1)} / 100 · ${item.payload.status || 'backend'}${item.payload.provisional ? ' · provisional' : ''}`, 'Health']}
                  />
                  <ReferenceLine y={60} stroke="#E5808A" strokeDasharray="4 4" />
                  <Area type="monotone" dataKey="score" stroke="#A78BFA" strokeWidth={2.5} fill="url(#motorHealthHistory)" connectNulls={false} />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-sm text-[#777181]">
                No LIVE health history available from the backend
              </div>
            )}
          </div>
        </article>

        <article className="gg-card p-5">
          <p className="text-[12px] text-[#9C96A8]">Current backend assessment</p>
          <div className="mt-4 flex items-end justify-between gap-3">
            <p className="text-4xl font-semibold text-white tabular-nums">{healthScore}</p>
            <span className={`rounded-full px-3 py-1 text-[10px] ${
              healthStatus === 'TRIPPED'
                ? 'gg-badge-critical'
                : healthStatus === 'NORMAL' || healthStatus === 'Healthy' || healthStatus === 'Good'
                  ? 'gg-badge-normal'
                  : healthStatus === 'CRITICAL' || healthStatus === 'Critical' || healthStatus === 'Protective trip'
                    ? 'gg-badge-critical'
                    : healthStatus === 'MONITORING_UNAVAILABLE'
                      ? 'bg-slate-500/15 text-slate-300'
                      : healthStatus === 'ANOMALY'
                        ? 'gg-badge-warning'
                        : 'gg-badge-warning'
            }`}>{healthStatus}</span>
          </div>
          {latestHealth?.provisional && (
            <p className="mt-3 rounded-lg border border-amber-500/20 bg-amber-500/5 p-3 text-xs text-amber-200">
              Insufficient rule inputs: the backend marks this health result provisional. It is not shown as healthy.
            </p>
          )}
          <div className="mt-5 space-y-3">
            {[
              ['Backend health band', stale ? 'STALE' : latestHealth?.provisional ? 'PROVISIONAL · incomplete inputs' : latestHealth?.band || 'Unavailable'],
              ['Backend severity', severity],
              ['Anomaly status', anomalyStatus],
              ['Triggered rules', triggeredRules.map((item) => item.rule_id).join(', ') || (rules.length ? 'None reported' : 'Unavailable')],
              ['Latest reading timestamp', formatMotorTimestamp(reading?.timestamp)],
              ['Risk score', 'Not provided by backend'],
            ].map(([label, value]) => (
              <div key={label} className="flex items-center justify-between gap-3 border-b border-white/[0.06] pb-2 text-xs">
                <span className="text-[#8E8999]">{label}</span>
                <strong className="text-right text-white">{value}</strong>
              </div>
            ))}
          </div>
        </article>
      </section>

      <section className="gg-card p-5">
        <div>
          <p className="text-sm font-medium text-white">Sensor readings and data-quality state</p>
          <p className="mt-1 text-[11px] text-[#777181]">Invalid, unavailable and disconnected inputs are kept distinct.</p>
        </div>
        <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {SENSOR_FIELDS.map((field) => {
            const result = getMotorSensorDisplay(reading, {
              ...field,
              validity: field.sensor,
            });
            return (
              <div key={field.field} className="rounded-xl border border-white/[0.07] bg-black/20 p-3">
                <p className="text-[10px] text-[#8E8999]">{field.label}</p>
                <p className="mt-2 text-lg font-semibold text-white">{result.value}</p>
                <p className={`mt-1 text-[10px] ${result.status === 'Valid' || result.status === 'Backend-derived' ? 'text-emerald-300' : 'text-amber-300'}`}>{result.status}</p>
              </div>
            );
          })}
          <div className="rounded-xl border border-white/[0.07] bg-black/20 p-3">
            <p className="text-[10px] text-[#8E8999]">Connectivity</p>
            <p className="mt-2 text-lg font-semibold text-white">{stale ? 'Stale / unavailable' : 'Receiving'}</p>
            <p className="mt-1 text-[10px] text-[#8E8999]">Based on live WebSocket status</p>
          </div>
        </div>
      </section>

      <section className="gg-card overflow-x-auto p-5">
        <p className="text-sm font-medium text-white">R1–R7 motor engine results</p>
        {!engineRules.length ? (
          <p className="mt-4 text-sm text-[#777181]">No motor-engine rule results are available yet.</p>
        ) : (
          <table className="mt-4 w-full text-left text-xs">
            <thead className="text-[#8E8999]">
              <tr>{['Rule', 'State', 'Value', 'Threshold', 'Reason', 'Deduction'].map((name) => <th key={name} className="border-b border-white/[0.08] px-3 py-2 font-medium">{name}</th>)}</tr>
            </thead>
            <tbody>
              {engineRules.map(([ruleId, result]) => (
                <tr key={ruleId} className="border-b border-white/[0.05] text-[#D8D3E0]">
                  <td className="px-3 py-3 font-semibold text-white">{ruleId}</td>
                  <td className="px-3 py-3">{result.state}</td>
                  <td className="px-3 py-3">{result.value == null ? '—' : Number(result.value).toFixed(2)}</td>
                  <td className="px-3 py-3">{result.threshold == null ? '—' : Number(result.threshold).toFixed(2)}</td>
                  <td className="px-3 py-3">{result.reason}</td>
                  <td className="px-3 py-3">{latestHealth?.breakdown?.[ruleId]?.deduction == null ? '—' : Number(latestHealth.breakdown[ruleId].deduction).toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="gg-card overflow-x-auto p-5">
        <p className="text-sm font-medium text-white">Health-score breakdown</p>
        <p className="mt-1 text-[11px] text-[#777181]">Backend health.breakdown</p>
        {breakdown.length === 0 ? (
          <p className="mt-4 text-sm text-[#777181]">No health breakdown in the current reading.</p>
        ) : (
          <table className="mt-4 w-full text-left text-xs">
            <thead className="text-[#8E8999]">
              <tr>
                {['rule_id', 'rule_name', 'weight', 'severity', 'multiplier', 'deduction'].map((field) => (
                <th key={field} className="border-b border-white/[0.08] px-3 py-2 font-medium">{field}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {breakdown.map(([ruleId, result]) => (
                <tr key={ruleId} className="border-b border-white/[0.05] text-[#D8D3E0]">
                <td className="px-3 py-3 font-semibold text-white">{ruleId}</td>
                <td className="px-3 py-3">{result.rule_name || 'Unavailable'}</td>
                <td className="px-3 py-3">{result.weight ?? '—'}</td>
                <td className="px-3 py-3">{result.severity || result.level || '—'}</td>
                <td className="px-3 py-3">{result.severity_multiplier == null ? '—' : Number(result.severity_multiplier).toFixed(2)}</td>
                <td className="px-3 py-3">{result.deduction == null ? '—' : Number(result.deduction).toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}

function HealthCard({ icon: Icon, label, value, detail, tone = 'violet' }) {
  const toneClass = {
    violet: 'text-violet-300',
    green: 'text-emerald-300',
    amber: 'text-amber-300',
    red: 'text-red-300',
    gray: 'text-slate-300',
  }[tone];
  return (
    <article className="gg-card p-5">
      <div className="flex items-center justify-between">
        <p className="text-[12px] text-[#9C96A8]">{label}</p>
        <Icon className={`h-4 w-4 ${toneClass}`} />
      </div>
      <p className="mt-3 text-3xl font-semibold text-white tabular-nums">{value}</p>
      {detail && <p className="mt-1 text-[10px] text-[#777181]">{detail}</p>}
    </article>
  );
}
