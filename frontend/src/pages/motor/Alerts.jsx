import React, { useEffect, useState } from 'react';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

export default function MotorAlertsPage({ onMenuClick }) {
  const [alerts, setAlerts] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    motorApi.getAlerts().then((items) => setAlerts(items || [])).catch((err) => setError(err.message));
  }, []);

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Alerts"
        subtitle="Active and cleared motor protection alerts"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          {error}
        </div>
      )}
      {alerts.length === 0 ? (
        <div className="gg-card p-6 text-sm text-[#8E8999]">No motor alerts.</div>
      ) : (
        <div className="space-y-3">
          {alerts.map((alert) => (
            <article key={alert.id} className="gg-card p-4 flex items-center justify-between">
              <div>
                <strong className="text-sm text-white">{alert.severity} — {alert.reason_code}</strong>
                <p className="mt-1 text-xs text-[#8E8999]">{alert.status} · hits {alert.hit_count}</p>
              </div>
              <span className="px-3 py-1 rounded-full text-[11px] gg-pill-outline text-[#D8D3E0]">
                {alert.status}
              </span>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
