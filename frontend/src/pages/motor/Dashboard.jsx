import React, { useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, Gauge, Thermometer, Zap } from 'lucide-react';
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine } from 'recharts';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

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
  const [overview, setOverview] = useState(null);
  const [latest, setLatest] = useState(null);
  const [health, setHealth] = useState(null);
  const [rules, setRules] = useState([]);
  const [runs, setRuns] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [overviewData, latestData, healthData, rulesData, runsData, alertsData] = await Promise.all([
          motorApi.getOverview('motor-A', 'LIVE'),
          motorApi.getLatest('motor-A', 'LIVE'),
          motorApi.getHealth('motor-A', 'LIVE'),
          motorApi.getRules('motor-A', 'LIVE'),
          motorApi.getRuns('motor-A', 'LIVE'),
          motorApi.getAlerts('motor-A', 'LIVE'),
        ]);
        if (!active) return;
        setOverview(overviewData);
        setLatest(latestData);
        setHealth(healthData?.latest || healthData);
        setRules(Array.isArray(rulesData) ? rulesData : []);
        setRuns(Array.isArray(runsData) ? runsData : []);
        setAlerts(Array.isArray(alertsData) ? alertsData : []);
        setError(null);
      } catch (err) {
        if (active) setError(err.message);
      }
    };
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const reading = latest?.reading;
  const feature = latest?.feature;
  const chartData = useMemo(() => {
    const points = Array.isArray(runs) ? runs.slice(0, 12).reverse() : [];
    return points.map((run, index) => ({
      label: run.started_at ? new Date(run.started_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : `R${index + 1}`,
      health: run.health_score != null ? Number(run.health_score) : Number(health?.score ?? 70),
    }));
  }, [runs, health]);

  const activeSeverity = health?.highest_active_severity || 'Normal';

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Dashboard"
        subtitle="Predictive maintenance overview for motor-A"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          Motor API unavailable: {error}
        </div>
      )}

      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <MetricCard icon={Gauge} label="Health score" value={health?.score ?? overview?.health_score ?? '--'} detail={health?.band || 'Live health'} tone={health?.score != null && health.score < 60 ? 'red' : 'green'} />
        <MetricCard icon={Activity} label="Rule count" value={overview?.rule_count ?? rules.length} detail="Configured R1-R7 rules" tone="violet" />
        <MetricCard icon={AlertTriangle} label="Active alerts" value={overview?.active_alert_count ?? alerts.length} detail="Live motor alerts" tone={alerts.length ? 'amber' : 'green'} />
        <MetricCard icon={Activity} label="Devices" value={overview?.devices_count ?? 1} detail="Connected motor assets" tone="violet" />
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-[1.4fr_1fr] gap-4">
        <article className="gg-card p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[12px] text-[#9C96A8]">Motor health trend</p>
              <p className="mt-1 text-sm font-medium text-white">Recent run health</p>
            </div>
            <span className="gg-pill-outline rounded-full px-3 py-1 text-[10px] text-[#B2AABD]">LIVE</span>
          </div>
          <div className="mt-4 h-64">
            {chartData.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                  <defs>
                    <linearGradient id="motorHealthArea" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#A78BFA" stopOpacity={0.32} />
                      <stop offset="95%" stopColor="#A78BFA" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(255,255,255,.05)" vertical={false} />
                  <XAxis dataKey="label" stroke="#7B7587" fontSize={10} tickLine={false} />
                  <YAxis domain={[0, 100]} stroke="#7B7587" fontSize={10} tickLine={false} />
                  <Tooltip contentStyle={{ background: '#17131D', border: '1px solid rgba(167,139,250,.25)', borderRadius: 10, fontSize: 12 }} />
                  <ReferenceLine y={60} stroke="#E5808A" strokeDasharray="4 4" />
                  <Area type="monotone" dataKey="health" stroke="#A78BFA" strokeWidth={2.5} fill="url(#motorHealthArea)" />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-sm text-[#777181]">
                No motor run history available
              </div>
            )}
          </div>
        </article>

        <article className="gg-card p-5">
          <p className="text-[12px] text-[#9C96A8]">Live motor status</p>
          <div className="mt-4 flex items-end justify-between">
            <div>
              <p className="text-4xl font-semibold text-white">{health?.score ?? '--'}</p>
              <p className="mt-1 text-sm text-violet-300">{health?.band || 'Unavailable'}</p>
            </div>
            <span className={`rounded-full px-3 py-1 text-[10px] ${
              activeSeverity === 'Critical' ? 'gg-badge-critical' : activeSeverity === 'Warning' ? 'gg-badge-warning' : 'gg-badge-normal'
            }`}>{activeSeverity}</span>
          </div>
          <div className="mt-5 grid grid-cols-2 gap-3">
            {[
              ['Motor temperature', reading?.t_motor, '°C', Thermometer],
              ['Ambient', reading?.t_amb, '°C', Thermometer],
              ['Current', reading?.current_mA == null ? null : reading.current_mA / 1000, 'A', Zap],
              ['Voltage', reading?.voltage_V, 'V', Zap],
            ].map(([label, value, unit, Icon]) => (
              <div key={label} className="rounded-xl border border-white/[0.07] bg-black/20 p-3">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] text-[#8E8999]">{label}</span>
                  <Icon className="h-3.5 w-3.5 text-violet-300" />
                </div>
                <p className="mt-2 text-lg font-semibold text-white">{value == null ? '--' : `${Number(value).toFixed(unit === 'A' ? 2 : 1)} ${unit}`}</p>
              </div>
            ))}
          </div>
        </article>
      </section>

      <section className="gg-card p-5">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-medium text-white">Motor rule status</p>
            <p className="mt-1 text-[11px] text-[#777181]">R1-R7 backend rule evaluations</p>
          </div>
        </div>
        <div className="mt-4 grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-2">
          {['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7'].map((ruleId) => {
            const rule = rules.find((item) => item.rule_id === ruleId);
            const severity = String(rule?.severity || 'NORMAL').toUpperCase();
            return (
              <div key={ruleId} className="rounded-xl border border-white/[0.07] bg-black/20 p-3 text-center">
                <p className="text-xs font-semibold text-white">{ruleId}</p>
                <p className={`mt-2 text-[10px] ${severity === 'CRITICAL' ? 'text-red-300' : severity === 'WARNING' ? 'text-amber-300' : 'text-emerald-300'}`}>
                  {severity}
                </p>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
