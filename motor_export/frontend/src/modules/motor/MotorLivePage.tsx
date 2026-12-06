import React from 'react';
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
import { MotorSourceBanner } from '../../components/motor/SourceBanner';
import { StatusBadge } from '../../components/StatusBadge';

export const MotorLivePage: React.FC = () => {
  const {
    source,
    latestReading,
    latestFeature,
    historyPoints,
    runtime,
    transitions,
    alerts,
    devices,
    rules,
  } = useMotor();

  const validity = latestReading?.validity_status || {};
  const device = devices[0];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-white">Motor Live Monitoring</h1>
          <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
            Real-time WebSocket stream, 5-sensor validity diagnostics, state transitions, and thermal/electrical charts.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge label={runtime?.motor_state || 'OFF'} />
          <StatusBadge label={device?.status || 'OFFLINE'} />
        </div>
      </div>

      <MotorSourceBanner />

      {/* Sensor Quality & Device Connectivity */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">5-Sensor Hardware Validity ({source})</h2>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
            {[
              ['dht22_temperature', 'DHT22 Temp', latestReading?.t_amb, '°C'],
              ['dht22_humidity', 'DHT22 Hum', latestReading?.humidity, '%'],
              ['ds18b20', 'DS18B20 Motor', latestReading?.t_motor, '°C'],
              ['ina219', 'INA219 Current', latestReading?.current_mA, 'mA'],
              ['sw420', 'SW-420 Vib', latestReading?.vibration_count, 'cnt'],
            ].map(([key, label, val, unit]) => {
              const info = validity[String(key)];
              const ok = info?.ok ?? false;
              const reason = info?.reason || 'NO_DATA';
              return (
                <div
                  key={String(key)}
                  className={`eng-subpanel p-3 border ${
                    info ? (ok ? 'border-emerald-500/30' : 'border-red-500/40') : 'border-[#282f3d]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-[11px] text-[#98a2b3]">{label}</span>
                    <StatusBadge label={reason} />
                  </div>
                  <div className="text-[16px] font-semibold text-white mono-num mt-1.5">
                    {val != null ? `${Number(val).toFixed(key === 'sw420' ? 0 : 2)} ${unit}` : '--'}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="lg:col-span-4 eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">ESP32 Node Status</h2>
          {!device ? (
            <div className="text-[12px] text-[#98a2b3]">No ESP32 device has reported yet.</div>
          ) : (
            <div className="space-y-1.5 text-[12px]">
              <div className="flex justify-between">
                <span className="text-[#98a2b3]">Device ID</span>
                <span className="mono-num text-white">{device.device_id}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#98a2b3]">Status</span>
                <StatusBadge label={device.status} />
              </div>
              <div className="flex justify-between">
                <span className="text-[#98a2b3]">Wi-Fi RSSI</span>
                <span className="mono-num text-white">{device.wifi_rssi ?? '--'} dBm</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#98a2b3]">Uptime</span>
                <span className="mono-num text-white">{device.uptime_s ?? '--'} s</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#98a2b3]">Last Heartbeat</span>
                <span className="mono-num text-slate-300">
                  {device.seconds_since_last_seen != null ? `${device.seconds_since_last_seen}s ago` : 'Never'}
                </span>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Time-Series Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">
            Thermal Profile (Motor vs Expected vs Ambient °C)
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
                <Line type="monotone" dataKey="expected_temp_C" name="Expected °C" stroke="#2dd4bf" dot={false} strokeDasharray="4 4" />
                <Line type="monotone" dataKey="t_amb" name="Ambient °C" stroke="#60a5fa" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">
            Electrical Load (Current mA &amp; Power W)
          </h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={historyPoints}>
                <CartesianGrid stroke="#252c38" strokeDasharray="3 3" />
                <XAxis dataKey="timeLabel" stroke="#98a2b3" fontSize={11} />
                <YAxis stroke="#98a2b3" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#12161e', border: '1px solid #394357', fontSize: 12 }} />
                <Legend />
                <Line type="monotone" dataKey="current_mA" name="Current (mA)" stroke="#38bdf8" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="power_W" name="Power (W)" stroke="#c084fc" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Derived Physics & Timelines */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">Engineered Features</h2>
          <div className="space-y-1.5 text-[12px]">
            {[
              ['Rise Rate (OLS)', latestFeature?.rise_rate_c_per_min != null ? `${latestFeature.rise_rate_c_per_min.toFixed(2)} °C/min` : '--'],
              ['Cooling Tau', latestFeature?.tau_s != null ? `${latestFeature.tau_s.toFixed(1)} s` : '--'],
              ['Physics Residual', latestFeature?.residual_K != null ? `${latestFeature.residual_K.toFixed(2)} K` : '--'],
              ['EWMA Residual', latestFeature?.ewma_residual_K != null ? `${latestFeature.ewma_residual_K.toFixed(2)} K` : '--'],
              ['Vibration Rate', latestFeature?.vibration_rate_per_min != null ? `${latestFeature.vibration_rate_per_min.toFixed(1)} /min` : '--'],
              ['Deg-Min (60m)', `${(latestFeature?.degree_minutes_window ?? 0).toFixed(2)}`],
            ].map(([k, v]) => (
              <div key={String(k)} className="flex justify-between py-1 border-b border-[#202633]">
                <span className="text-[#98a2b3]">{k}</span>
                <span className="mono-num text-white">{v}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">State Transitions</h2>
          <div className="max-h-56 overflow-y-auto space-y-2 text-[12px]">
            {transitions.length === 0 ? (
              <div className="text-[#98a2b3]">No transitions recorded yet.</div>
            ) : (
              transitions.map((t) => (
                <div key={t.id} className="eng-subpanel p-2">
                  <div className="text-white font-medium">
                    {t.from_state} → {t.to_state}
                  </div>
                  <div className="text-[11px] text-[#98a2b3] mono-num">
                    {t.ts.slice(0, 19).replace('T', ' ')} · {t.reason}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">Active Rules &amp; Alert Feed</h2>
          <div className="max-h-56 overflow-y-auto space-y-2 text-[12px]">
            {rules.filter((r) => r.status === 'TRIGGERED').map((r) => (
              <div key={r.rule_id} className="eng-subpanel p-2 flex items-center justify-between">
                <span className="text-white">{r.rule_id}: {r.reason}</span>
                <StatusBadge label={r.level || 'Warning'} />
              </div>
            ))}
            {alerts.slice(0, 6).map((al) => (
              <div key={al.id} className="eng-subpanel p-2 flex items-center justify-between">
                <span className="text-slate-300 truncate mr-2">{al.reason}</span>
                <StatusBadge label={al.severity} />
              </div>
            ))}
            {rules.filter((r) => r.status === 'TRIGGERED').length === 0 && alerts.length === 0 && (
              <div className="text-[#98a2b3]">No active rules or alerts.</div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
