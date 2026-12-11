import React from 'react';
import { Activity, AlertTriangle, Gauge, Thermometer, Zap } from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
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

const READING_FIELDS = [
  { label: 'Ambient temperature', field: 't_amb', validity: 'dht22_temperature', raw: 't_amb', unit: '°C', icon: Thermometer },
  { label: 'Humidity', field: 'humidity', validity: 'dht22_humidity', raw: 'humidity', unit: '%RH', icon: Activity },
  { label: 'Motor surface temperature', field: 't_motor', validity: 'ds18b20', raw: 't_motor', unit: '°C', icon: Thermometer },
  { label: 'Current', field: 'current_mA', validity: 'ina219', channel: 'current_mA', raw: 'current_mA', unit: 'mA', icon: Zap },
  { label: 'Voltage', field: 'voltage_V', validity: 'ina219', channel: 'voltage_V', raw: 'voltage_V', unit: 'V', icon: Zap },
  { label: 'Power', field: 'power_W_derived', validity: 'ina219', raw: 'power_W', unit: 'W', icon: Zap },
  { label: 'Vibration count', field: 'vibration_count', validity: 'sw420', raw: 'vibration_count', unit: 'count', decimals: 0, icon: Activity },
];

function MetricCard({ icon: Icon, label, value, detail, tone = 'violet' }) {
  const toneClass = {
    violet: 'text-violet-300',
    amber: 'text-amber-300',
    red: 'text-red-300',
    green: 'text-emerald-300',
  }[tone];
  return (
    <article className="gg-card p-5">
      <div className="flex items-center justify-between">
        <p className="text-[12px] text-[#9C96A8]">{label}</p>
        <Icon className={`h-4 w-4 ${toneClass}`} />
      </div>
      <p className="mt-3 text-3xl font-semibold text-white tabular-nums">{value}</p>
      {detail && <p className="mt-1 text-[10px] text-[#776F82]">{detail}</p>}
    </article>
  );
}

export default function MotorDashboardPage({ onMenuClick }) {
  const {
    reading,
    status,
    lastUpdatedAt,
    pendingUpdate,
    isDemo,
    isSimulationOrReplay,
    rules: ctxRules,
    healthHistory,
    healthHistoryIsDemo,
    telemetryHistory,
    telemetryHistoryIsDemo,
    alerts,
    monitoringFailedSensor,
    monitoringOk,
    criticalCount,
    primaryReason,
    evaluationComplete,
    partial,
  } = useMotorContext();
  const motorEngine = reading?.motor_engine || {};
  const latestHealth = reading?.health || null;
  const dataQuality = reading?.data_quality || null;
  const rules = ctxRules;
  const stale = !isDemo && status !== 'live';
  const lastReceived = reading?.timestamp || null;
  const healthDisplay = formatMotorHealthScore(reading);
  const engineDisplay = formatMotorEngineStatus(reading, status);
  const healthScore = healthDisplay.text;
  const healthStatus = engineDisplay.text;
  const severity = isDemo
    ? 'DEMO'
    : !latestHealth || latestHealth.status === 'PROVISIONAL'
      ? 'Unavailable'
      : latestHealth?.highest_active_severity || 'None reported';
  const anomalyStatus = isDemo
    ? 'DEMO'
    : motorEngine.status
      ? ['ANOMALY', 'CRITICAL'].includes(motorEngine.status)
        ? 'Detected'
        : motorEngine.status === 'MONITORING_UNAVAILABLE' ? 'Unavailable' : 'None reported'
      : getMotorAnomalyStatus(reading, rules);
  const healthChartData = healthHistory;
  const telemetryChartData = telemetryHistory;
  const triggeredRules = rules.filter((rule) => rule.status === 'TRIGGERED');
  const newestRules = rules.slice(0, 8);

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Dashboard"
        subtitle="Backend-driven predictive maintenance overview for motor-A"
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
          <p className="text-sm font-semibold text-white">
            {reading?.is_demo
              ? 'DEMO VALUES · waiting for first LIVE reading'
              : status === 'live' && pendingUpdate
                ? 'LIVE reading pending · next 2-minute display update'
                : `LIVE telemetry · ${status === 'live' ? 'RECEIVING' : reading ? 'STALE' : 'NO LIVE DATA'}`}
          </p>
          <p className="mt-1 text-xs text-[#8E8999]">
            Latest LIVE record: {formatMotorTimestamp(lastReceived)}
          </p>
          <p className="mt-1 text-xs text-[#8E8999]">
            Last successful update: {formatMotorTimestamp(lastUpdatedAt)}
          </p>
        </div>
        {motorEngine.status && (
          <div className="gg-card flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <p className="text-sm font-semibold text-white">Engine status: {motorEngine.status}</p>
              {(motorEngine.partial || !motorEngine.monitoring_ok) && (
                <p className="mt-1 text-xs text-amber-200">Partial monitoring · inspect Motor Health for sensor and rule details.</p>
              )}
            </div>
            <span className="text-xs text-[#B2AABD]">
              Temperature trip {motorEngine.temp_trip ? 'ON' : 'OFF'} · Current trip {motorEngine.current_trip ? 'ON' : 'OFF'}
            </span>
          </div>
        )}
        {!monitoringOk && monitoringFailedSensor && (
          <div className="gg-card border-amber-500/40 bg-amber-950/20 p-2 flex items-center gap-2">
            <span className="text-xs text-amber-200">MONITORING: {monitoringFailedSensor} unavailable</span>
          </div>
        )}
        <span className="gg-pill-outline rounded-full px-3 py-1 text-[10px] text-[#B2AABD]">
          Source: {reading?.is_demo ? 'DEMO' : reading?.source || 'LIVE'}
        </span>
      </div>

      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <MetricCard icon={Gauge} label="Health score" value={healthScore} detail={healthStatus} tone={healthStatus === 'Healthy' || healthStatus === 'Good' ? 'green' : healthStatus === 'Critical' || healthStatus === 'Protective trip' ? 'red' : 'amber'} />
        <MetricCard icon={AlertTriangle} label="Anomaly status" value={anomalyStatus} detail={triggeredRules.map((rule) => rule.rule_id).join(', ') || 'Backend rule result'} tone={anomalyStatus === 'Detected' ? 'red' : anomalyStatus === 'None reported' ? 'green' : 'amber'} />
        <MetricCard icon={Activity} label="Severity" value={severity} detail="Backend-reported" tone={severity === 'Critical' ? 'red' : severity === 'Warning' ? 'amber' : 'violet'} />
        <MetricCard icon={Activity} label="Motor state" value={reading?.state || 'Unavailable'} detail="Backend-reported" tone="violet" />
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <article className="gg-card p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[12px] text-[#9C96A8]">Backend health trend</p>
              <p className="mt-1 text-sm font-medium text-white">
                {healthHistoryIsDemo ? 'DEMO TREND · waiting for persisted history' : 'Persisted LIVE health history'}
              </p>
            </div>
            <span className={`gg-pill-outline rounded-full px-3 py-1 text-[10px] ${healthHistoryIsDemo ? 'text-slate-400' : 'text-emerald-300'}`}>
              {healthHistoryIsDemo ? 'DEMO TREND' : 'LIVE'}
            </span>
          </div>
          <div className="mt-4 h-64">
            {healthChartData.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={healthChartData} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                  <defs>
                    <linearGradient id="motorHealthArea" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#A78BFA" stopOpacity={0.32} />
                      <stop offset="95%" stopColor="#A78BFA" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(255,255,255,.05)" vertical={false} />
                  <XAxis dataKey="time" stroke="#7B7587" fontSize={10} tickLine={false} minTickGap={24} />
                  <YAxis domain={[0, 100]} stroke="#7B7587" fontSize={10} tickLine={false} />
                  <Tooltip contentStyle={{ background: '#17131D', border: '1px solid rgba(167,139,250,.25)', borderRadius: 10, fontSize: 12 }} formatter={(value, _name, item) => [`${Number(value).toFixed(1)} / 100${item.payload.provisional ? ' · provisional' : ''}`, 'Backend health']} />
                  <ReferenceLine y={60} stroke="#E5808A" strokeDasharray="4 4" />
                  <Area type="monotone" dataKey="score" stroke="#A78BFA" strokeWidth={2.5} fill="url(#motorHealthArea)" connectNulls={false} />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-sm text-[#777181]">
                No persisted LIVE health history available
              </div>
            )}
          </div>
        </article>

        <article className="gg-card p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[12px] text-[#9C96A8]">Sensor temperature history</p>
              <p className="mt-1 text-sm font-medium text-white">
                {telemetryHistoryIsDemo ? 'DEMO TREND · waiting for accepted telemetry' : 'Actual accepted telemetry · LIVE'}
              </p>
            </div>
            <span className={`gg-pill-outline rounded-full px-3 py-1 text-[10px] ${telemetryHistoryIsDemo ? 'text-slate-400' : 'text-emerald-300'}`}>
              {telemetryHistoryIsDemo ? 'DEMO TREND' : 'LIVE'}
            </span>
          </div>
          <div className="mt-4 h-64">
            {telemetryChartData.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={telemetryChartData} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                  <CartesianGrid stroke="rgba(255,255,255,.05)" vertical={false} />
                  <XAxis dataKey="time" stroke="#7B7587" fontSize={10} tickLine={false} minTickGap={24} />
                  <YAxis stroke="#7B7587" fontSize={10} tickLine={false} />
                  <Tooltip contentStyle={{ background: '#17131D', border: '1px solid rgba(167,139,250,.25)', borderRadius: 10, fontSize: 12 }} />
                  <Legend />
                  <Line type="monotone" dataKey="ambient" name="Ambient °C" stroke="#60A5FA" dot={false} connectNulls={false} />
                  <Line type="monotone" dataKey="motor" name="Surface °C" stroke="#F59E0B" dot={false} connectNulls={false} />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-sm text-[#777181]">
                No valid LIVE temperature history available
              </div>
            )}
          </div>
        </article>
      </section>

      <section className="gg-card p-5">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-medium text-white">Latest LIVE sensor readings</p>
            <p className="mt-1 text-[11px] text-[#777181]">
              Timestamp: {formatMotorTimestamp(reading?.timestamp)}
            </p>
          </div>
          <span className="text-xs text-[#8E8999]">Data quality: {dataQuality?.score == null ? 'Unavailable' : `${dataQuality.score}%`}</span>
        </div>
        <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {READING_FIELDS.map((field) => {
            const Icon = field.icon;
            const result = getMotorSensorDisplay(reading, field);
            const powerSource = field.field === 'power_W_derived' && reading?.power_W_derived != null ? 'derived' : null;
            return (
              <div key={field.field} className="rounded-xl border border-white/[0.07] bg-black/20 p-3">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] text-[#8E8999]">{field.label}</span>
                  <Icon className="h-3.5 w-3.5 text-violet-300" />
                </div>
                <p className="mt-2 text-lg font-semibold text-white">{result.value}</p>
                <p className={`mt-1 text-[10px] ${result.status === 'Valid' ? 'text-emerald-300' : 'text-amber-300'}`}>
                  {result.status}{powerSource ? ` · ${powerSource}` : ''}
                </p>
              </div>
            );
          })}
          <div className="rounded-xl border border-white/[0.07] bg-black/20 p-3">
            <p className="text-[10px] text-[#8E8999]">Risk</p>
            <p className="mt-2 text-lg font-semibold text-white">Unavailable</p>
            <p className="mt-1 text-[10px] text-[#8E8999]">No backend risk value provided</p>
          </div>
        </div>
      </section>

      <section className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <article className="gg-card p-5">
          <div>
            <p className="text-sm font-medium text-white">Current backend rule results</p>
            <p className="mt-1 text-[11px] text-[#777181]">Rule outcomes from the LIVE reading</p>
          </div>
          <div className="mt-4 space-y-2">
            {newestRules.map((rule, index) => (
              <div key={`${rule.rule_id}-${index}`} className="rounded-xl border border-white/[0.07] bg-black/20 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong className="text-xs text-white">{rule.rule_id} · {rule.level || rule.status}</strong>
                  <span className="text-[10px] text-[#8E8999]">{rule.status}</span>
                </div>
                <p className="mt-1 text-xs text-[#B2AABD]">{rule.reason || 'No backend explanation provided'}</p>
                <p className="mt-1 text-[10px] text-[#777181]">
                  Value: {rule.value ?? 'Unavailable'} · Threshold: {rule.threshold ?? 'Unavailable'} · {rule.reason_code ?? 'No reason code'}
                </p>
              </div>
            ))}
            {!newestRules.length && <p className="text-sm text-[#777181]">No rule results in the current reading.</p>}
          </div>
        </article>

        <article className="gg-card p-5">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-white">Active LIVE alerts</p>
              <p className="mt-1 text-[11px] text-[#777181]">Backend-persisted motor alerts</p>
            </div>
            <span className="text-xs text-[#8E8999]">
              {reading?.trip_active ? 'TRIP ACTIVE' : 'NO ACTIVE TRIP'}
            </span>
          </div>
          <div className="mt-4 space-y-2">
            {alerts.filter((a) => a.status === 'ACTIVE').length === 0 ? (
              <p className="text-sm text-[#777181]">NO ACTIVE ALERTS</p>
            ) : (
              alerts.filter((a) => a.status === 'ACTIVE').slice(0, 5).map((alert) => (
                <div key={alert.id} className="rounded-xl border border-white/[0.07] bg-black/20 p-3 text-xs">
                  <strong className="text-white">{alert.severity} — {alert.rule_id || alert.alert_kind}</strong>
                  <p className="mt-1 text-[#B2AABD]">{alert.reason || alert.reason_code}</p>
                </div>
              ))
            )}
          </div>
        </article>
      </section>

      <section className="gg-card p-5">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-medium text-white">Latest R1–R7 backend status</p>
            <p className="mt-1 text-[11px] text-[#777181]">No client-side anomaly classification</p>
          </div>
        </div>
        <div className="mt-4 grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-2">
          {['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7'].map((ruleId) => {
            const rule = rules.find((item) => item.rule_id === ruleId);
            const fmt = formatMotorRuleDisplay(rule);
            const level = rule?.level;
            const statusClass = level === 'Critical'
              ? 'text-red-300'
              : level === 'Warning'
                ? 'text-amber-300'
                : fmt.status === 'OK'
                  ? 'text-emerald-300'
                  : 'text-slate-400';
            return (
              <div key={ruleId} className="rounded-xl border border-white/[0.07] bg-black/20 p-3 text-center">
                <p className="text-xs font-semibold text-white">{ruleId}</p>
                <p className={`mt-2 text-[10px] ${statusClass}`}>{fmt.status}</p>
                <p className="mt-1 text-[10px] text-[#8E8999]">{fmt.level}</p>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
