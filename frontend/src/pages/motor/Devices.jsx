import React, { useEffect, useState } from 'react';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

export default function MotorDevicesPage({ onMenuClick }) {
  const [devices, setDevices] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    motorApi.getDevices().then((items) => setDevices(items || [])).catch((err) => setError(err.message));
  }, []);

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Devices"
        subtitle="Registered motor assets and active status"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          {error}
        </div>
      )}
      {devices.length === 0 ? (
        <div className="gg-card p-6 text-sm text-[#8E8999]">No motor devices yet.</div>
      ) : (
        <div className="space-y-3">
          {devices.map((device) => (
            <article key={device.motor_id} className="gg-card p-4 flex items-center justify-between">
              <strong className="text-sm text-white">{device.name || device.motor_id}</strong>
              <span className="px-3 py-1 rounded-full text-[11px] gg-badge-normal">{device.status}</span>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
