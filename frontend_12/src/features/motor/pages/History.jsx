import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { motorApi } from '../services/motorApi';

export default function MotorHistoryPage() {
  const [runs, setRuns] = useState([]);
  const [error, setError] = useState(null);
  useEffect(() => { motorApi.getRuns().then((items) => setRuns(items || [])).catch((err) => setError(err.message)); }, []);
  return (
    <div className="space-y-6">
      <Header title="Motor History" subtitle="Motor runs and recorded sessions" />
      {error && <div className="gridguard-card p-4 text-red-300">{error}</div>}
      {runs.length === 0 ? <div className="gridguard-card p-6 text-slate-400">No motor runs yet.</div> :
        <div className="gridguard-card divide-y divide-slate-800">{runs.map((run) => <div key={run.run_id} className="p-4 flex justify-between"><span className="text-slate-300">{run.run_id}</span><span className="text-xs text-slate-400">{run.status}</span></div>)}</div>}
    </div>
  );
}
