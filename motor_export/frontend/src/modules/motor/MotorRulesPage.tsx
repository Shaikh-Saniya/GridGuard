import React, { useEffect, useState } from 'react';
import { useMotor } from '../../context/MotorContext';
import { MotorSourceBanner } from '../../components/motor/SourceBanner';
import { StatusBadge } from '../../components/StatusBadge';
import { motorApi } from '../../services/motorApi';
import type { MotorRuleStatusRecord } from '../../types/motor';

const RULE_META: Record<string, { name: string; description: string; condition: string }> = {
  R1: {
    name: 'High Ambient Temperature',
    description: 'Detects elevated ambient temperature above absolute limits or rolling baseline.',
    condition: 'T_amb >= warn/crit OR (T_amb - baseline_mean) >= delta_warn/crit',
  },
  R2: {
    name: 'High Load + High Ambient',
    description: 'Combined electrical overload and thermal ambient stress.',
    condition: 'T_amb >= 38/42 °C AND I / I_rated >= 0.90/1.00',
  },
  R3: {
    name: 'Abnormal Temperature Rise Rate',
    description: 'Detects rapid casing temperature climb via OLS regression over 300s.',
    condition: 'dT_motor/dt >= 2.0 / 5.0 °C/min (min 30 samples)',
  },
  R4: {
    name: 'Excess Temperature Under Normal Load',
    description: 'Thermal physics residual exceeding model prediction under nominal load & ambient.',
    condition: '|T_motor - T_expected| >= 5.0 / 8.0 K within nominal load/ambient band',
  },
  R5: {
    name: 'Slow Cooling',
    description: 'Monitors exponential cooling time constant tau_s during COOLING state.',
    condition: 'tau_s / baseline_tau_s >= 1.5 / 2.0 while COOLING',
  },
  R6: {
    name: 'Repeated Abnormal Thermal Cycles',
    description: 'Counts repeated thermal excursions above 55°C + 20°C swing or fast rise.',
    condition: 'cycle_count_abnormal >= 100 / 200',
  },
  R7: {
    name: 'Cumulative Thermal Stress',
    description: 'Time-integrated degree-minutes above 55°C reference over rolling 60-min window.',
    condition: 'degree_minutes_window >= 1000 / 2000 deg-min',
  },
};

export const MotorRulesPage: React.FC = () => {
  const { motorId, source, rules, config } = useMotor();
  const [events, setEvents] = useState<MotorRuleStatusRecord[]>([]);
  const [selectedRule, setSelectedRule] = useState<string>('');

  useEffect(() => {
    motorApi
      .getRuleEvents(motorId, source, 100, selectedRule || undefined)
      .then(setEvents)
      .catch(() => setEvents([]));
  }, [motorId, source, selectedRule, rules]);

  const ruleMap = Object.fromEntries(rules.map((r) => [r.rule_id, r]));

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-white">Motor Rules R1–R7</h1>
        <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
          Live status, configured thresholds, measured values, and historical evaluation timeline for R1–R7.
        </p>
      </div>

      <MotorSourceBanner />

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {Object.entries(RULE_META).map(([rid, meta]) => {
          const cur = ruleMap[rid];
          const cfgBlock = config?.rules?.[rid];
          return (
            <div key={rid} className="eng-panel p-4 flex flex-col justify-between space-y-3">
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-[14px] font-semibold text-white">
                    {rid} — {meta.name}
                  </div>
                  <StatusBadge label={cur?.level || cur?.status || 'UNAVAILABLE'} />
                </div>
                <p className="text-[12px] text-[#98a2b3]">{meta.description}</p>
                <div className="eng-subpanel p-2.5 text-[11.5px] text-slate-300 space-y-1">
                  <div><strong className="text-slate-100">Condition:</strong> {meta.condition}</div>
                  <div className="mono-num">
                    <strong className="text-slate-100">Status:</strong> {cur?.status || 'UNAVAILABLE'} ({cur?.reason || 'No data'})
                  </div>
                  <div className="mono-num">
                    <strong className="text-slate-100">Measured:</strong> {cur?.value != null ? cur.value.toFixed(3) : '--'} ·{' '}
                    <strong className="text-slate-100">Threshold:</strong> {cur?.threshold ?? '--'}
                  </div>
                  <div className="mono-num text-[11px] text-[#98a2b3]">
                    Last evaluated: {cur?.ts ? cur.ts.slice(0, 19).replace('T', ' ') : 'Never'}
                  </div>
                </div>
              </div>
              {cfgBlock && (
                <div className="text-[11px] text-slate-400 mono-num truncate">
                  Config: {JSON.stringify(cfgBlock)}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div className="eng-panel p-4">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <h2 className="text-[14px] font-medium text-white">Rule Evaluation History ({source})</h2>
          <select
            value={selectedRule}
            onChange={(e) => setSelectedRule(e.target.value)}
            className="px-2.5 py-1 rounded bg-[#0e1116] border border-[#2d3646] text-[12px] text-slate-200"
          >
            <option value="">All Rules (R1–R7)</option>
            {Object.keys(RULE_META).map((rid) => (
              <option key={rid} value={rid}>{rid}</option>
            ))}
          </select>
        </div>
        <div className="max-h-72 overflow-y-auto overflow-x-auto">
          <table className="w-full text-left text-[12px]">
            <thead>
              <tr className="border-b border-[#262d3b] text-[#98a2b3]">
                <th className="py-2 pr-3">Timestamp</th>
                <th className="py-2 pr-3">Rule</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Level</th>
                <th className="py-2 pr-3">Value</th>
                <th className="py-2 pr-3">Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#202633]">
              {events.map((ev, idx) => (
                <tr key={ev.id || idx}>
                  <td className="py-1.5 pr-3 mono-num text-slate-300">{(ev.ts || '').slice(0, 19).replace('T', ' ')}</td>
                  <td className="py-1.5 pr-3 font-medium text-white">{ev.rule_id}</td>
                  <td className="py-1.5 pr-3"><StatusBadge label={ev.status} /></td>
                  <td className="py-1.5 pr-3"><StatusBadge label={ev.level || 'UNAVAILABLE'} /></td>
                  <td className="py-1.5 pr-3 mono-num text-slate-200">{ev.value != null ? ev.value.toFixed(3) : '--'}</td>
                  <td className="py-1.5 pr-3 text-[#98a2b3]">{ev.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
