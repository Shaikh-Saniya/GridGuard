import React, { useEffect, useState } from 'react';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { motorApi } from '../../services/motorApi';
import type { MotorDeviceStatus } from '../../types/motor';

export const DeviceManagementPage: React.FC = () => {
  const [devices, setDevices] = useState<MotorDeviceStatus[]>([]);
  const [deviceId, setDeviceId] = useState('esp32-motor-A');
  const [motorId, setMotorId] = useState('motor-A');
  const [name, setName] = useState('ESP32 Bench Motor Node');
  const [hardwareProfile, setHardwareProfile] = useState('dc_bench_12v');
  const [heartbeatTimeout, setHeartbeatTimeout] = useState(15);
  const [apiKey, setApiKey] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const loadDevices = async () => {
    const list = await motorApi.listDevices();
    setDevices(list);
  };

  useEffect(() => {
    void loadDevices();
    const id = window.setInterval(() => void loadDevices(), 4000);
    return () => window.clearInterval(id);
  }, []);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    try {
      await motorApi.registerDevice({
        device_id: deviceId,
        motor_id: motorId,
        name,
        hardware_profile: hardwareProfile,
        heartbeat_timeout_s: heartbeatTimeout,
        api_key: apiKey.trim() || undefined,
      });
      setMsg(`Device ${deviceId} registered/updated.`);
      setApiKey('');
      await loadDevices();
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Failed to register device');
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-white">Device Management &amp; ESP32 IoT</h1>
          <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
            Register ESP32 hardware nodes, monitor heartbeat connectivity, RSSI, sensor health, and electrical safety profiles.
          </p>
        </div>
        <button
          onClick={() => void loadDevices()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#2e3748] text-[12px] text-slate-200 cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {/* Electrical Safety Warning */}
      <div className="eng-panel p-4 border-amber-500/40 bg-amber-500/10 flex items-start gap-3">
        <ShieldAlert className="w-5 h-5 text-amber-300 shrink-0 mt-0.5" />
        <div className="text-[12px] text-amber-100 space-y-1">
          <div className="font-semibold">Hardware Electrical Safety Notice — INA219 vs 230 V AC Mains</div>
          <p className="text-amber-100/85">
            The INA219 sensor is rated strictly for low-voltage DC (0–26 V DC). NEVER wire an INA219 directly to 230 V AC mains.
            Use <code>dc_bench_12v</code> / <code>dc_bench_24v</code> for INA219 bench motors, or galvanically isolated AC CT/VT transducers for <code>ac_isolated_230v</code>.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Registered Devices */}
        <div className="lg:col-span-7 eng-panel p-4 space-y-3">
          <h2 className="text-[14px] font-medium text-white">Connected &amp; Registered Devices ({devices.length})</h2>
          {devices.length === 0 ? (
            <div className="text-[12.5px] text-[#98a2b3] py-6 text-center">
              No ESP32 devices registered or connected yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {devices.map((d) => (
                <div key={d.device_id} className="eng-subpanel p-3.5 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-semibold text-white mono-num">{d.device_id}</span>
                      <span className="text-[12px] text-[#98a2b3] ml-2">({d.name} → {d.motor_id})</span>
                    </div>
                    <StatusBadge label={d.status} />
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11.5px] mono-num text-slate-300">
                    <div>Profile: {d.hardware_profile}</div>
                    <div>RSSI: {d.wifi_rssi ?? '--'} dBm</div>
                    <div>Uptime: {d.uptime_s ?? '--'} s</div>
                    <div>Last seen: {d.seconds_since_last_seen != null ? `${d.seconds_since_last_seen}s` : 'Never'}</div>
                    <div>Ingests: {d.total_ingests}</div>
                    <div>Rejected: {d.rejected_ingests}</div>
                    <div>Auth: {d.auth_configured ? 'API Key' : 'Open'}</div>
                    <div>INA219 Safe: {d.ina219_safe_for_profile ? 'Yes (DC)' : 'Isolated Req'}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Registration Form */}
        <div className="lg:col-span-5 eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">Register / Update ESP32 Device</h2>
          <form onSubmit={(e) => void handleRegister(e)} className="space-y-3 text-[12px]">
            <div>
              <label className="block text-[#98a2b3] mb-1">Device ID</label>
              <input
                value={deviceId}
                onChange={(e) => setDeviceId(e.target.value)}
                required
                className="w-full px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-white mono-num"
              />
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-[#98a2b3] mb-1">Motor ID</label>
                <input
                  value={motorId}
                  onChange={(e) => setMotorId(e.target.value)}
                  required
                  className="w-full px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-white mono-num"
                />
              </div>
              <div>
                <label className="block text-[#98a2b3] mb-1">Heartbeat Timeout (s)</label>
                <input
                  type="number"
                  min={5}
                  max={3600}
                  value={heartbeatTimeout}
                  onChange={(e) => setHeartbeatTimeout(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-white mono-num"
                />
              </div>
            </div>
            <div>
              <label className="block text-[#98a2b3] mb-1">Display Name</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-white"
              />
            </div>
            <div>
              <label className="block text-[#98a2b3] mb-1">Electrical Hardware Profile</label>
              <select
                value={hardwareProfile}
                onChange={(e) => setHardwareProfile(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-white"
              >
                <option value="dc_bench_12v">dc_bench_12v (INA219 safe)</option>
                <option value="dc_bench_24v">dc_bench_24v (INA219 safe)</option>
                <option value="ac_isolated_230v">ac_isolated_230v (Isolated CT/VT required)</option>
              </select>
            </div>
            <div>
              <label className="block text-[#98a2b3] mb-1">Optional Device API Key (X-Device-Key)</label>
              <input
                type="password"
                placeholder="Leave blank to keep open / unchanged"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-white"
              />
            </div>
            {err && <div className="text-red-300">{err}</div>}
            {msg && <div className="text-emerald-300">{msg}</div>}
            <button
              type="submit"
              className="w-full py-2 rounded bg-teal-500 text-slate-950 font-medium hover:bg-teal-400 cursor-pointer"
            >
              Save Device Registration
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
