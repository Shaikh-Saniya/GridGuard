import React, { useEffect, useState } from 'react';
import { useMotor } from '../../context/MotorContext';
import { MotorSourceBanner } from '../../components/motor/SourceBanner';
import { StatusBadge } from '../../components/StatusBadge';
import { motorApi } from '../../services/motorApi';

export const MotorHistoryPage: React.FC = () => {
  const { motorId, source, historyPoints, transitions } = useMotor();
  const [baselines, setBaselines] = useState<any[]>([]);
  const [minSamples, setMinSamples] = useState<number>(30);

  useEffect(() => {
    motorApi
      .getBaselines(motorId, source)
      .then((res) => {
        setBaselines(res.baselines || []);
        setMinSamples(res.min_samples_required || 30);
      })
      .catch(() => setBaselines([]));
  }, [motorId, source, historyPoints.length]);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-white">Motor History &amp; Baselines</h1>
        <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
          Persisted motor sensor/feature observations, rolling baselines (min {minSamples} samples), and state transition log.
        </p>
      </div>

      <MotorSourceBanner />

      {/* Baselines */}
      <div className="eng-panel p-4">
        <h2 className="text-[14px] font-medium text-white mb-3">Rolling Baselines ({source})</h2>
        {baselines.length === 0 ? (
          <div className="text-[12px] text-[#98a2b3]">
            No baselines collected for {source} yet. LIVE and RECORDED collect baselines organically from valid readings without fabrication.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[12px]">
              <thead>
                <tr className="border-b border-[#262d3b] text-[#98a2b3]">
                  <th className="py-2 pr-3">Metric</th>
                  <th className="py-2 pr-3">Mean</th>
                  <th className="py-2 pr-3">Std</th>
                  <th className="py-2 pr-3">P50</th>
                  <th className="py-2 pr-3">P95</th>
                  <th className="py-2 pr-3">Samples</th>
                  <th className="py-2 pr-3">Origin</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#202633]">
                {baselines.map((b) => (
                  <tr key={b.metric}>
                    <td className="py-1.5 pr-3 font-medium text-white">{b.metric}</td>
                    <td className="py-1.5 pr-3 mono-num text-slate-200">{b.mean?.toFixed(3)}</td>
                    <td className="py-1.5 pr-3 mono-num text-slate-300">{b.std?.toFixed(3)}</td>
                    <td className="py-1.5 pr-3 mono-num text-slate-300">{b.p50?.toFixed(3)}</td>
                    <td className="py-1.5 pr-3 mono-num text-slate-300">{b.p95?.toFixed(3)}</td>
                    <td className="py-1.5 pr-3 mono-num text-teal-300">{b.sample_count} / {minSamples}</td>
                    <td className="py-1.5 pr-3">
                      <StatusBadge label={b.seeded ? 'SIMULATED' : 'MEASURED'} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Recent Observations Table */}
      <div className="eng-panel p-4">
        <h2 className="text-[14px] font-medium text-white mb-3">
          Recent Observations ({historyPoints.length})
        </h2>
        <div className="max-h-80 overflow-y-auto overflow-x-auto">
          <table className="w-full text-left text-[12px]">
            <thead>
              <tr className="border-b border-[#262d3b] text-[#98a2b3]">
                <th className="py-2 pr-3">Time</th>
                <th className="py-2 pr-3">T_amb</th>
                <th className="py-2 pr-3">T_motor</th>
                <th className="py-2 pr-3">Current (mA)</th>
                <th className="py-2 pr-3">Voltage (V)</th>
                <th className="py-2 pr-3">Power (W)</th>
                <th className="py-2 pr-3">Residual (K)</th>
                <th className="py-2 pr-3">Deg-Min</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#202633]">
              {[...historyPoints].reverse().slice(0, 60).map((p, idx) => (
                <tr key={idx}>
                  <td className="py-1.5 pr-3 mono-num text-slate-300">{p.ts.slice(0, 19).replace('T', ' ')}</td>
                  <td className="py-1.5 pr-3 mono-num text-slate-200">{p.t_amb?.toFixed(2) ?? '--'}</td>
                  <td className="py-1.5 pr-3 mono-num text-amber-300">{p.t_motor?.toFixed(2) ?? '--'}</td>
                  <td className="py-1.5 pr-3 mono-num text-blue-300">{p.current_mA?.toFixed(1) ?? '--'}</td>
                  <td className="py-1.5 pr-3 mono-num text-slate-200">{p.voltage_V?.toFixed(2) ?? '--'}</td>
                  <td className="py-1.5 pr-3 mono-num text-slate-200">{p.power_W?.toFixed(2) ?? '--'}</td>
                  <td className="py-1.5 pr-3 mono-num text-teal-300">{p.residual_K?.toFixed(2) ?? '--'}</td>
                  <td className="py-1.5 pr-3 mono-num text-slate-300">{p.degree_minutes_window.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* State Transitions */}
      <div className="eng-panel p-4">
        <h2 className="text-[14px] font-medium text-white mb-3">State Transition History</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[12px]">
          {transitions.map((t) => (
            <div key={t.id} className="eng-subpanel p-2.5 flex items-center justify-between">
              <div>
                <span className="font-medium text-white">{t.from_state} → {t.to_state}</span>
                <div className="text-[11px] text-[#98a2b3]">{t.reason}</div>
              </div>
              <span className="mono-num text-[11px] text-slate-400">{t.ts.slice(0, 19).replace('T', ' ')}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
