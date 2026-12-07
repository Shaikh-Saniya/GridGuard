import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { motorApi } from '../services/motorApi';

export default function MotorSimulationPage() {
  const [scenarios, setScenarios] = useState([]);
  const [active, setActive] = useState([]);
  const [error, setError] = useState(null);
  useEffect(() => {
    Promise.all([motorApi.getSimulationScenarios(), motorApi.getActiveSimulations()])
      .then(([items, runs]) => { setScenarios(items || []); setActive(runs || []); })
      .catch((err) => setError(err.message));
  }, []);
  return (
    <div className="space-y-6">
      <Header title="Motor Simulation" subtitle="Start and monitor motor scenarios" />
      {error && <div className="gridguard-card p-4 text-red-300">{error}</div>}
      <section className="grid md:grid-cols-2 gap-4">
        {scenarios.map((item) => (
          <article key={item.scenario} className="gridguard-card p-5">
            <strong className="text-white">{item.scenario}</strong>
            <p className="mt-2 text-xs text-slate-400">{item.description || 'Simulation scenario'}</p>
          </article>
        ))}
        {scenarios.length === 0 && <div className="gridguard-card p-6 text-slate-400">No simulation scenarios available.</div>}
      </section>
      {active.length > 0 && <div className="gridguard-card p-4 text-sm text-slate-300">{active.length} active simulation(s)</div>}
    </div>
  );
}
