import React, { useEffect, useState } from 'react';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

export default function MotorHistoryPage({ onMenuClick }) {
  const [runs, setRuns] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    motorApi.getRuns().then((items) => setRuns(items || [])).catch((err) => setError(err.message));
  }, []);

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="History"
        subtitle="Recorded, simulated, and replayed motor sessions"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          {error}
        </div>
      )}
      {runs.length === 0 ? (
        <div className="gg-card p-6 text-sm text-[#8E8999]">No motor runs yet.</div>
      ) : (
        <div className="gg-card divide-y divide-white/[0.06]">
          {runs.map((run) => (
            <div key={run.run_id} className="p-4 flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-sm font-medium text-white">{run.run_id}</p>
                <p className="mt-1 text-xs text-[#8E8999]">{run.source} · {run.scenario || 'LIVE'} · {run.motor_id}</p>
              </div>
              <span className="px-3 py-1 rounded-full text-[11px] gg-pill-outline text-[#D8D3E0]">{run.status}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
