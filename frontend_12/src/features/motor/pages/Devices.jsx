import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { motorApi } from '../services/motorApi';

export default function MotorDevicesPage() {
  const [devices, setDevices] = useState([]);
  const [error, setError] = useState(null);
  useEffect(() => {
    motorApi.getDevices?.().then((items) => setDevices(items || [])).catch((err) => setError(err.message));
  }, []);
  return (
    <div className="space-y-6">
      <Header title="Motor Devices" subtitle="Registered motor assets" />
      {error && <div className="gridguard-card p-4 text-red-300">{error}</div>}
      {devices.length === 0 ? <div className="gridguard-card p-6 text-slate-400">No motor devices yet.</div> :
        devices.map((device) => <article key={device.motor_id} className="gridguard-card p-4 flex justify-between"><strong className="text-white">{device.name || device.motor_id}</strong><span className="text-xs text-slate-400">{device.status}</span></article>)}
    </div>
  );
}
