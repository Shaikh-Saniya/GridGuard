import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { motorApi } from '../services/motorApi';

export default function MotorAlertsPage() {
  const [alerts, setAlerts] = useState([]);
  const [error, setError] = useState(null);
  useEffect(() => { motorApi.getAlerts().then((items) => setAlerts(items || [])).catch((err) => setError(err.message)); }, []);
  return (
    <div className="space-y-6">
      <Header title="Motor Alerts" subtitle="Active and cleared motor alerts" />
      {error && <div className="gridguard-card p-4 text-red-300">{error}</div>}
      {alerts.length === 0 ? <div className="gridguard-card p-6 text-slate-400">No motor alerts.</div> :
        alerts.map((alert) => <article key={alert.id} className="gridguard-card p-4"><strong className="text-white">{alert.severity} - {alert.reason_code}</strong><p className="text-xs text-slate-400">{alert.status} - hits {alert.hit_count}</p></article>)}
    </div>
  );
}
