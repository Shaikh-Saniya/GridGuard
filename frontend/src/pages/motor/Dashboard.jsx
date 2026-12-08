import React, { useEffect, useState } from 'react';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

export default function MotorDashboardPage({ onMenuClick }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    motorApi.getOverview()
      .then(setData)
      .catch((err) => setError(err.message));
  }, []);

  const cards = [
    ['Health score', data?.health_score ?? '--'],
    ['Rule count', data?.rule_count ?? 0],
    ['Active alerts', data?.active_alert_count ?? 0],
    ['Devices', data?.devices_count ?? 0],
  ];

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
          {error}
        </div>
      )}
      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {cards.map(([label, value]) => (
          <article key={label} className="gg-card p-5">
            <p className="text-xs text-[#8E8999]">{label}</p>
            <p className="mt-2 text-3xl font-semibold text-white tabular-nums">{value}</p>
          </article>
        ))}
      </section>
    </div>
  );
}
