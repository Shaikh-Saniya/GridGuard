import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { motorApi } from '../services/motorApi';

export default function MotorHealthPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { motorApi.getHealth().then(setData).catch((err) => setError(err.message)); }, []);
  const history = data?.history || [];
  return (
    <div className="space-y-6">
      <Header title="Motor Health" subtitle="Health score history" />
      {error && <div className="gridguard-card p-4 text-red-300">{error}</div>}
      {history.length === 0 ? <div className="gridguard-card p-6 text-slate-400">No health history available.</div> :
        <div className="gridguard-card p-5">
          {history.slice(-20).map((item) => (
            <div key={item.id} className="flex justify-between border-b border-slate-800 py-3 text-sm">
              <span className="text-slate-300">{item.band}</span><strong className="text-white">{item.score}</strong>
            </div>
          ))}
        </div>}
    </div>
  );
}
