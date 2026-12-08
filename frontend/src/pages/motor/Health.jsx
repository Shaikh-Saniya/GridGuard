import React, { useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, Gauge, Thermometer } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

function HealthCard({ icon: Icon, label, value, detail, tone = 'violet' }) {
  const toneClass = {
    violet: 'text-violet-300',
    green: 'text-emerald-300',
    amber: 'text-amber-300',
    red: 'text-red-300',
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

export default function MotorHealthPage({ onMenuClick }) {
  const [health, setHealth] = useState(null);
  const [latest, setLatest] = useState(null);
  const [dq, setDq] = useState(null);
  const [rules, setRules] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [healthData, latestData, dqData, rulesData, alertsData] = await Promise.all([
          motorApi.getHealth('motor-A', 'LIVE'),
          motorApi.getLatest('motor-A', 'LIVE'),
          motorApi.getDataQuality('motor-A', 'LIVE'),
          motorApi.getRules('motor-A', 'LIVE'),
          motorApi.getAlerts('motor-A', 'LIVE'),
        ]);
        if (!active) return;
        setHealth(healthData);
        setLatest(latestData);
        setDq(dqData);
        setRules(Array.isArray(rulesData) ? rulesData : []);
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

  const history = Array.isArray(health?.history) ? health.history : [];
  const latestHealth = health?.latest || history[history.length - 1] || null;
  const chartData = useMemo(() => history.map((item) => ({
    time: item.ts ? new Date(item.ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '',
    score: Number(item.score),
    band: item.band,
  })).filter((item) => Number.isFinite(item.score)), [history]);

  const score = latestHealth?.score;
  const band = latestHealth?.band || 'Unavailable';
  const activeAlerts = alerts.filter((item) => item.status === 'ACTIVE');
  const criticalRules = rules.filter((item) => String(item.severity).toUpperCase() === 'CRITICAL');
  const warningRules = rules.filter((item) => String(item.severity).toUpperCase() === 'WARNING');

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Health"
        subtitle="Health score history and band progression"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          Motor health API unavailable: {error}
        </div>
      )}

      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <HealthCard icon={Gauge} label="Health score" value={score != null ? `${Number(score).toFixed(1)} / 100` : '--'} detail={band} tone={score != null && score < 60 ? 'red' : score != null && score < 80 ? 'amber' : 'green'} />
        <HealthCard icon={Activity} label="Data quality" value={dq?.score != null ? `${dq.score}%` : '--'} detail={dq ? `${dq.valid_sensors ?? 0}/${dq.total_sensors ?? 5} valid sensors` : 'Unavailable'} tone={dq?.score != null && dq.score < 80 ? 'amber' : 'green'} />
        <HealthCard icon={AlertTriangle} label="Active alerts" value={activeAlerts.length} detail={`${criticalRules.length} critical rules`} tone={activeAlerts.length ? 'amber' : 'green'} />
        <HealthCard icon={Thermometer} label="Motor temperature" value={latest?.reading?.t_motor != null ? `${latest.reading.t_motor} °C` : '--'} detail="Latest backend reading" tone="violet" />
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-[1.45fr_1fr] gap-4">
        <article className="gg-card p-5">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-[12px] text-[#9C96A8]">Health score history</p>
              <p className="mt-1 text-sm font-medium text-white">Motor-A · Live source</p>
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
                  <Tooltip contentStyle={{ background: '#17131D', border: '1px solid rgba(167,139,250,.25)', borderRadius: 10, fontSize: 12 }} formatter={(value) => [`${Number(value).toFixed(1)} / 100`, 'Health']} />
                  <ReferenceLine y={60} stroke="#E5808A" strokeDasharray="4 4" />
                  <Area type="monotone" dataKey="score" stroke="#A78BFA" strokeWidth={2.5} fill="url(#motorHealthHistory)" />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-sm text-[#777181]">
                No motor health history available from the backend
              </div>
            )}
          </div>
        </article>

        <article className="gg-card p-5">
          <p className="text-[12px] text-[#9C96A8]">Current health band</p>
          <div className="mt-4 flex items-end justify-between">
            <p className="text-5xl font-semibold text-white tabular-nums">{score != null ? Number(score).toFixed(1) : '--'}</p>
            <span className={`rounded-full px-3 py-1 text-[10px] ${band === 'Critical' ? 'gg-badge-critical' : band === 'Warning' ? 'gg-badge-warning' : 'gg-badge-normal'}`}>{band}</span>
          </div>
          <div className="mt-5 space-y-3">
            {[
              ['Data quality score', dq?.score],
              ['Critical rule hits', criticalRules.length],
              ['Warning rule hits', warningRules.length],
              ['Active alerts', activeAlerts.length],
              ['Valid sensors', dq ? `${dq.valid_sensors ?? 0}/${dq.total_sensors ?? 5}` : '--'],
            ].map(([label, value]) => (
              <div key={label} className="flex items-center justify-between border-b border-white/[0.06] pb-2 text-xs">
                <span className="text-[#8E8999]">{label}</span>
                <strong className="text-white">{value ?? '--'}</strong>
              </div>
            ))}
          </div>
        </article>
      </section>

      <section className="gg-card p-5">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-medium text-white">Motor rule contribution</p>
            <p className="mt-1 text-[11px] text-[#777181]">Latest R1-R7 backend evaluations</p>
          </div>
        </div>
        <div className="mt-4 grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-2">
          {['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7'].map((ruleId) => {
            const rule = rules.find((item) => item.rule_id === ruleId);
            const severity = String(rule?.severity || 'NORMAL').toUpperCase();
            return (
              <div key={ruleId} className="rounded-xl border border-white/[0.07] bg-black/20 p-3 text-center">
                <p className="text-xs font-semibold text-white">{ruleId}</p>
                <p className={`mt-2 text-[10px] ${severity === 'CRITICAL' ? 'text-red-300' : severity === 'WARNING' ? 'text-amber-300' : 'text-emerald-300'}`}>{severity}</p>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
