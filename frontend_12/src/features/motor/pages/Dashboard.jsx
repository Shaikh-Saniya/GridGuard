import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { motorApi } from '../services/motorApi';

export default function MotorDashboardPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    motorApi.getOverview?.()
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
    <div className="space-y-6">
      <Header title="Motor Dashboard" subtitle="Predictive maintenance overview" />
      {error && <div className="gridguard-card p-4 border-l-4 border-red-500 text-red-300">{error}</div>}
      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {cards.map(([label, value]) => (
          <article key={label} className="gridguard-card p-5">
            <p className="text-xs text-slate-400">{label}</p>
            <p className="mt-2 text-3xl font-black text-white">{value}</p>
          </article>
        ))}
      </section>
    </div>
  );
}
