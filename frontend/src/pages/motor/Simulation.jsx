import React, { useCallback, useEffect, useState } from 'react';
import { Play, Square } from 'lucide-react';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

export default function MotorSimulationPage({ onMenuClick }) {
  const [scenarios, setScenarios] = useState([]);
  const [active, setActive] = useState([]);
  const [speed, setSpeed] = useState(2);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    Promise.all([motorApi.getSimulationScenarios(), motorApi.getActiveSimulations()])
      .then(([items, runs]) => {
        setScenarios(items || []);
        setActive(runs || []);
        setError(null);
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 2500);
    return () => window.clearInterval(timer);
  }, [load]);

  const handleStart = async (scenarioName) => {
    try {
      await motorApi.startSimulation({
        motor_id: 'motor-A',
        scenario: scenarioName,
        speed_multiplier: speed,
        duration_s: 180,
      });
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleStop = async (simRunId) => {
    try {
      await motorApi.stopSimulation(simRunId);
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Simulation"
        subtitle="Start and monitor isolated SIMULATION physics scenarios for motor-A"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
        rightContent={
          <label className="flex items-center gap-2 text-xs text-[#D8D3E0]">
            Speed
            <select
              value={speed}
              onChange={(e) => setSpeed(Number(e.target.value))}
              className="rounded-lg border border-white/15 bg-black/50 px-2.5 py-1.5 text-xs text-white"
            >
              {[1, 2, 5, 10].map((v) => (
                <option key={v} value={v}>{v}x</option>
              ))}
            </select>
          </label>
        }
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          {error}
        </div>
      )}
      <section className="grid md:grid-cols-2 gap-4">
        {scenarios.map((item) => (
          <article key={item.scenario} className="gg-card p-5 flex items-start justify-between gap-4">
            <div>
              <strong className="text-sm text-white">{item.scenario}</strong>
              <p className="mt-1.5 text-xs text-[#8E8999]">{item.description || 'Simulation scenario'}</p>
            </div>
            <button
              type="button"
              onClick={() => handleStart(item.scenario)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-medium gg-btn-primary cursor-pointer shrink-0"
            >
              <Play className="w-3.5 h-3.5" /> Start
            </button>
          </article>
        ))}
        {scenarios.length === 0 && (
          <div className="gg-card p-6 text-sm text-[#8E8999]">No simulation scenarios available.</div>
        )}
      </section>
      {active.length > 0 && (
        <section className="gg-card p-5 space-y-3">
          <h3 className="text-sm font-medium text-white">Active simulations ({active.length})</h3>
          {active.map((run) => (
            <div key={run.sim_run_id} className="gg-card-inner p-3.5 flex items-center justify-between gap-3">
              <div className="text-xs">
                <p className="text-white font-medium">{run.scenario} · {run.motor_id}</p>
                <p className="text-[#8E8999] mt-0.5">{run.sim_run_id} · {run.speed_multiplier}x</p>
              </div>
              <button
                type="button"
                onClick={() => handleStop(run.sim_run_id)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs text-red-300 border border-red-500/30 bg-red-500/10 cursor-pointer"
              >
                <Square className="w-3 h-3" /> Stop
              </button>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
