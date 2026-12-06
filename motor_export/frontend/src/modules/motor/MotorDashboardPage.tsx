import React from 'react';
import { useNavigate } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import { useMotor } from '../../context/MotorContext';
import { MotorSourceBanner } from '../../components/motor/SourceBanner';
import { StatusBadge } from '../../components/StatusBadge';
import { motorApi } from '../../services/motorApi';

export const MotorDashboardPage: React.FC = () => {
  const navigate = useNavigate();
  const {
    motorId,
    source,
    overview,
    latestReading,
    latestFeature,
    health,
    dq,
    rules,
    runtime,
    alerts,
    devices,
    error,
    refreshAll,
  } = useMotor();

  const motorState = runtime?.motor_state || overview?.motor_state || 'OFF';
  const activeRules = rules.filter((r) => r.status === 'TRIGGERED');
  const activeAlerts = alerts.filter((a) => a.status === 'ACTIVE');
  const primaryDevice = devices[0];

  const handleResetTrip = async () => {
    try {
      await motorApi.resetProtection(motorId, source, source !== 'LIVE');
      await refreshAll();
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Unable to reset protective trip');
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-white">Motor Dashboard</h1>
          <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
            Operational overview for {motorId} — sensors, state machine, R1–R7 rules, health score, and ESP32 connectivity.
          </p>
        </div>
        <button
          onClick={() => void refreshAll()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#2e3748] text-[12px] text-slate-200 hover:border-teal-500/50 cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      <MotorSourceBanner />

      {error && (
        <div className="p-3 rounded bg-red-500/15 border border-red-500/35 text-red-200 text-[12.5px]">
          {error}
        </div>
      )}

      {runtime?.protective_trip_latched && (
        <div className="eng-panel p-4 border-red-500/60 bg-red-500/10 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-[13px] font-semibold text-red-300">
              PROTECTIVE TRIP LATCHED ({runtime.protective_trip_rule})
            </div>
            <div className="text-[12px] text-red-200/80 mt-0.5">
              Software protective trip remains latched until fault clears for 30s with &ge;3 valid sensors and operator reset.
            </div>
          </div>
          <button
            onClick={() => void handleResetTrip()}
            className="px-3 py-1.5 rounded bg-red-500/25 border border-red-400/50 text-red-100 text-[12px] cursor-pointer hover:bg-red-500/35"
          >
            Acknowledge &amp; Reset Trip
          </button>
        </div>
      )}

      {/* Top KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Motor State</div>
          <div className="mt-2">
            <StatusBadge label={motorState} className="text-[13px] px-2.5 py-1" />
          </div>
          <div className="text-[11px] text-slate-400 mt-2">
            Last updated: {latestReading ? latestReading.ts.slice(0, 19).replace('T', ' ') : 'No readings'}
          </div>
        </div>

        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Health Score</div>
          <div className={`text-2xl font-semibold mono-num mt-1 ${
            !health ? 'text-white' : health.score >= 80 ? 'text-emerald-400' : health.score >= 50 ? 'text-amber-300' : 'text-red-400'
          }`}>
            {health ? health.score.toFixed(1) : '--'}
          </div>
          <div className="mt-1 flex items-center gap-2">
            <StatusBadge label={health?.band || 'Unavailable'} />
            {health?.provisional && <span className="text-[10.5px] text-amber-300">PROVISIONAL</span>}
          </div>
        </div>

        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Data Quality</div>
          <div className="text-2xl font-semibold text-teal-300 mono-num mt-1">
            {dq ? `${dq.score.toFixed(0)}%` : '--'}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            {dq?.valid_sensors ?? 0}/{dq?.total_sensors ?? 5} valid sensors
          </div>
        </div>

        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Active Rules / Alerts</div>
          <div className="text-2xl font-semibold text-amber-300 mono-num mt-1">
            {activeRules.length} / {activeAlerts.length}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            Triggered rules / Active alerts
          </div>
        </div>

        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">ESP32 Connectivity</div>
          <div className="mt-2">
            <StatusBadge label={primaryDevice?.status || 'OFFLINE'} />
          </div>
          <div className="text-[11px] text-slate-400 mt-2">
            {primaryDevice?.connected
              ? `RSSI ${primaryDevice.wifi_rssi ?? '--'} dBm · ${primaryDevice.seconds_since_last_seen ?? 0}s ago`
              : 'No active ESP32 heartbeat'}
          </div>
        </div>
      </div>

      {/* Sensor Telemetry Grid */}
      <div className="eng-panel p-4">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-[14px] font-medium text-white">Latest Sensor &amp; Feature Telemetry ({source})</h2>
          <button
            onClick={() => navigate('/motor/live')}
            className="text-[12px] text-teal-300 hover:underline cursor-pointer"
          >
            Open Live Monitoring →
          </button>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
          {[
            ['Ambient Temp', latestFeature?.t_amb ?? latestReading?.t_amb, '°C'],
            ['Humidity', latestFeature?.humidity ?? latestReading?.humidity, '%RH'],
            ['Casing Temp', latestFeature?.t_motor ?? latestReading?.t_motor, '°C'],
            ['Voltage', latestFeature?.voltage_V ?? latestReading?.voltage_V, 'V'],
            ['Current', latestFeature?.current_mA ?? latestReading?.current_mA, 'mA'],
            ['Power', latestFeature?.power_W ?? latestReading?.power_W, 'W'],
            ['Vibration', latestReading?.vibration_count, 'cnt'],
            ['Delta T', latestFeature?.delta_t, '°C'],
          ].map(([label, val, unit]) => (
            <div key={String(label)} className="eng-subpanel p-3">
              <div className="text-[11px] text-[#98a2b3]">{label}</div>
              <div className="text-[16px] font-semibold text-white mono-num mt-1">
                {val != null ? `${Number(val).toFixed(label === 'Vibration' ? 0 : 2)} ${unit}` : '--'}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Active Rules & Recent Alerts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="eng-panel p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-[14px] font-medium text-white">R1–R7 Rule Status Summary</h2>
            <button
              onClick={() => navigate('/motor/rules')}
              className="text-[12px] text-teal-300 hover:underline cursor-pointer"
            >
              View all rules →
            </button>
          </div>
          {rules.length === 0 ? (
            <div className="text-[12.5px] text-[#98a2b3] py-6 text-center">
              No motor rule evaluations yet for source {source}.
            </div>
          ) : (
            <div className="space-y-2">
              {rules.map((r) => (
                <div key={r.rule_id} className="eng-subpanel p-2.5 flex items-center justify-between gap-2 text-[12px]">
                  <div className="min-w-0">
                    <div className="font-medium text-white">
                      {r.rule_id} — <span className="text-slate-300 font-normal">{r.reason}</span>
                    </div>
                    <div className="text-[11px] text-[#98a2b3] mono-num">
                      Value: {r.value != null ? r.value.toFixed(2) : '--'} · Threshold: {r.threshold ?? '--'}
                    </div>
                  </div>
                  <StatusBadge label={r.level || r.status} />
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="eng-panel p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-[14px] font-medium text-white">Recent Motor Alerts ({source})</h2>
            <button
              onClick={() => navigate('/motor/alerts')}
              className="text-[12px] text-teal-300 hover:underline cursor-pointer"
            >
              Manage alerts →
            </button>
          </div>
          {alerts.length === 0 ? (
            <div className="text-[12.5px] text-[#98a2b3] py-6 text-center">
              No alerts recorded for source {source}.
            </div>
          ) : (
            <div className="space-y-2">
              {alerts.slice(0, 7).map((al) => (
                <div key={al.id} className="eng-subpanel p-2.5 flex items-center justify-between gap-2 text-[12px]">
                  <div className="min-w-0">
                    <div className="font-medium text-white truncate">
                      {al.rule_id || al.alert_kind}: {al.reason}
                    </div>
                    <div className="text-[11px] text-[#98a2b3] mono-num">
                      {al.last_seen_ts.slice(0, 19).replace('T', ' ')} · hits: {al.hit_count}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <StatusBadge label={al.severity} />
                    <StatusBadge label={al.status} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
