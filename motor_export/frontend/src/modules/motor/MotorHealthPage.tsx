import React, { useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useMotor } from '../../context/MotorContext';
import { MotorSourceBanner } from '../../components/motor/SourceBanner';
import { StatusBadge } from '../../components/StatusBadge';
import { motorApi } from '../../services/motorApi';

export const MotorHealthPage: React.FC = () => {
  const { motorId, source, health, healthHistory, latestFeature, runtime, trips, refreshAll } = useMotor();
  const [resetMsg, setResetMsg] = useState<string | null>(null);
  const [resetErr, setResetErr] = useState<string | null>(null);

  const breakdown = health?.breakdown_json || health?.breakdown || {};
  const chartData = healthHistory.map((h) => ({
    time: (h.ts || '').slice(11, 19),
    score: h.score,
  }));

  const handleReset = async () => {
    setResetErr(null);
    setResetMsg(null);
    try {
      await motorApi.resetProtection(motorId, source, false);
      setResetMsg('Protective trip reset successfully.');
      await refreshAll();
    } catch (err) {
      setResetErr(err instanceof Error ? err.message : 'Reset rejected');
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-white">Motor Health &amp; Protection</h1>
        <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
          Weighted R1–R7 health score, cumulative thermal stress, abnormal cycles, and latched software protective trips.
        </p>
      </div>

      <MotorSourceBanner />

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Health Score</div>
          <div className={`text-3xl font-semibold mono-num mt-1 ${
            !health ? 'text-white' : health.score >= 80 ? 'text-emerald-400' : health.score >= 50 ? 'text-amber-300' : 'text-red-400'
          }`}>
            {health ? health.score.toFixed(2) : '--'}
          </div>
          <div className="mt-1.5 flex items-center gap-2">
            <StatusBadge label={health?.band || 'Unavailable'} />
          </div>
        </div>

        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Deg-Min (60m Window)</div>
          <div className="text-2xl font-semibold text-amber-300 mono-num mt-1">
            {(runtime?.degree_minutes_window ?? latestFeature?.degree_minutes_window ?? 0).toFixed(2)}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">Warn 1000 · Crit 2000</div>
        </div>

        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Deg-Min (Lifetime)</div>
          <div className="text-2xl font-semibold text-cyan-300 mono-num mt-1">
            {(runtime?.degree_minutes_lifetime ?? latestFeature?.degree_minutes_lifetime ?? 0).toFixed(2)}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">Above 55.0 °C ref</div>
        </div>

        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Abnormal Cycles</div>
          <div className="text-2xl font-semibold text-white mono-num mt-1">
            {runtime?.cycle_count_abnormal ?? latestFeature?.cycle_count_abnormal ?? 0}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">Warn 100 · Crit 200</div>
        </div>

        <div className="eng-panel p-4">
          <div className="text-[11.5px] text-[#98a2b3]">Protective Trip Status</div>
          <div className="mt-2">
            <StatusBadge label={runtime?.protective_trip_latched ? 'PROTECTIVE_TRIP' : 'NORMAL'} />
          </div>
          <div className="text-[11px] text-slate-400 mt-2">
            {runtime?.protective_trip_latched
              ? `Rule: ${runtime.protective_trip_rule} (Latched)`
              : 'Software interlock clear'}
          </div>
        </div>
      </div>

      {/* Protective Trip Control & Disclaimer */}
      <div className="eng-panel p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[14px] font-medium text-white">Software Protective Trip Latch &amp; Safe Reset</h2>
            <p className="text-[11.5px] text-[#98a2b3] mt-0.5">
              Diagnostic software trip indicator only (not certified hardware protection). Requires casing &lt; 85 °C &amp; current &lt; 1.5× rated for 30 s with &ge;3 valid sensors before reset.
            </p>
          </div>
          {runtime?.protective_trip_latched && (
            <button
              onClick={() => void handleReset()}
              className="px-3.5 py-1.5 rounded bg-red-500/20 border border-red-400/50 text-red-100 text-[12px] cursor-pointer"
            >
              Reset Protective Trip
            </button>
          )}
        </div>
        {resetErr && <div className="text-[12px] text-red-300">{resetErr}</div>}
        {resetMsg && <div className="text-[12px] text-emerald-300">{resetMsg}</div>}
      </div>

      {/* Health Trend + Rule Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">Health Score Trend ({source})</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData}>
                <CartesianGrid stroke="#252c38" strokeDasharray="3 3" />
                <XAxis dataKey="time" stroke="#98a2b3" fontSize={11} />
                <YAxis domain={[0, 100]} stroke="#98a2b3" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#12161e', border: '1px solid #394357', fontSize: 12 }} />
                <Area type="monotone" dataKey="score" stroke="#2dd4bf" fill="#2dd4bf" fillOpacity={0.18} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-5 eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">Contributing Rule Deductions</h2>
          {Object.keys(breakdown).length === 0 ? (
            <div className="text-[12px] text-[#98a2b3] py-6">
              {health?.status === 'PROTECTIVE_TRIP'
                ? 'Score overridden to 0.0 due to active PROTECTIVE_TRIP latch.'
                : 'No health breakdown available yet.'}
            </div>
          ) : (
            <div className="space-y-2 text-[12px]">
              {Object.entries(breakdown).map(([rid, info]) => (
                <div key={rid} className="eng-subpanel p-2.5 flex items-center justify-between">
                  <div>
                    <span className="font-medium text-white">{rid}</span>
                    <span className="text-[#98a2b3] ml-2">
                      Warning deduction: -{info.warning_deduction ?? info.weight} · Critical deduction: -{info.critical_deduction ?? info.weight}
                    </span>
                    {info.applied && (
                      <span className="ml-2 text-[10.5px] text-amber-300">(applied max)</span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="mono-num text-amber-300">-{Number(info.deduction || 0).toFixed(2)}</span>
                    <StatusBadge label={info.level || 'Normal'} />
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="mt-3 text-[11px] text-slate-400">
            Note: Health score is a deterministic diagnostic indicator and not a certified failure probability.
          </div>
        </div>
      </div>

      {/* Trip Event History */}
      <div className="eng-panel p-4">
        <h2 className="text-[14px] font-medium text-white mb-3">Protective Trip Event History</h2>
        {trips.length === 0 ? (
          <div className="text-[12px] text-[#98a2b3]">No protective trip events recorded.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[12px]">
              <thead>
                <tr className="border-b border-[#262d3b] text-[#98a2b3]">
                  <th className="py-2 pr-3">Latched At</th>
                  <th className="py-2 pr-3">Rule</th>
                  <th className="py-2 pr-3">Value / Threshold</th>
                  <th className="py-2 pr-3">Active</th>
                  <th className="py-2 pr-3">Reset At</th>
                  <th className="py-2 pr-3">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#202633]">
                {trips.map((tr) => (
                  <tr key={tr.id}>
                    <td className="py-2 pr-3 mono-num text-white">{tr.latched_at.slice(0, 19).replace('T', ' ')}</td>
                    <td className="py-2 pr-3 text-red-300 font-medium">{tr.trip_rule}</td>
                    <td className="py-2 pr-3 mono-num text-slate-300">
                      {tr.trigger_value ?? '--'} / {tr.threshold ?? '--'}
                    </td>
                    <td className="py-2 pr-3"><StatusBadge label={tr.active ? 'CRITICAL' : 'NORMAL'} /></td>
                    <td className="py-2 pr-3 mono-num text-slate-400">
                      {tr.reset_at ? tr.reset_at.slice(0, 19).replace('T', ' ') : '--'}
                    </td>
                    <td className="py-2 pr-3">
                      {!tr.acknowledged && (
                        <button
                          onClick={() => void motorApi.acknowledgeTrip(tr.id).then(refreshAll)}
                          className="px-2 py-0.5 rounded bg-teal-500/15 border border-teal-500/35 text-teal-200 text-[11px] cursor-pointer"
                        >
                          Acknowledge
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
