import React, { useEffect, useState } from 'react';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

export default function MotorHealthPage({ onMenuClick }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    motorApi.getHealth().then(setData).catch((err) => setError(err.message));
  }, []);

  const history = data?.history || [];

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Health"
        subtitle="Health score history and band progression"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          {error}
        </div>
      )}
      {history.length === 0 ? (
        <div className="gg-card p-6 text-sm text-[#8E8999]">No health history available.</div>
      ) : (
        <div className="gg-card p-5 divide-y divide-white/[0.06]">
          {history.slice(-20).reverse().map((item) => (
            <div key={item.id} className="flex items-center justify-between py-3 text-sm">
              <span className="text-[#D8D3E0]">{item.band}</span>
              <strong className="text-white tabular-nums">{item.score}</strong>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
