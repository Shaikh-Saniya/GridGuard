import React from 'react';
import { useNavigate } from 'react-router-dom';
import TopBar from '../../components/layout/TopBar';
import { useMotorContext } from '../../context/MotorContext';
import { formatMotorRuleDisplay } from '../../utils/motorFallback';

export default function MotorRules({ onMenuClick }) {
  const navigate = useNavigate();
  const { reading, status, isDemo, rules, isSimulationOrReplay, source, monitoringFailedSensor, monitoringOk } = useMotorContext();
  const breakdown = reading?.health?.breakdown && typeof reading.health.breakdown === 'object'
    ? reading.health.breakdown
    : {};

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Rules"
        subtitle={`Current backend R1–R7 rule results · ${source}`}
        onMenuClick={onMenuClick}
        showSampleToggle={false}
        rightContent={
          <button
            onClick={() => navigate('/monitor')}
            className="px-4 py-1.5 rounded-full text-[12px] gg-pill-outline cursor-pointer"
          >
            ← Back to Devices & Sensors
          </button>
        }
      />

      {isSimulationOrReplay && (
        <div className="gg-card border-amber-500/40 bg-amber-950/20 p-3 flex items-center justify-between">
          <p className="text-sm font-semibold text-amber-200">SIMULATION: NOT LIVE DATA — {source}</p>
          <span className="gg-pill-outline rounded-full px-3 py-1 text-[10px] text-amber-300">Source: {source}</span>
        </div>
      )}
      {!monitoringOk && monitoringFailedSensor && (
        <div className="gg-card border-amber-500/40 bg-amber-950/20 p-2 flex items-center gap-2">
          <span className="text-xs text-amber-200">MONITORING: {monitoringFailedSensor} unavailable</span>
        </div>
      )}
      {status !== 'live' && (
        <div role="status" className="gg-card border-l-4 border-amber-500 p-4 text-sm text-amber-200">
          {isDemo ? 'DEMO RULE fallback active — waiting for LIVE backend reading.' : `Live rule data is ${status}; waiting for a current backend reading.`}
        </div>
      )}

      <div className="gg-card overflow-x-auto p-5">
        {rules.length === 0 ? (
          <p className="text-sm text-[#8E8999]">No rule results in the current reading.</p>
        ) : (
          <table className="w-full min-w-[760px] text-left text-xs">
            <thead className="text-[#8E8999]">
              <tr>
                {['rule_id', 'weight', 'status', 'severity', 'multiplier', 'deduction', 'value', 'threshold', 'reason', 'reason_code'].map((field) => (
                  <th key={field} className="border-b border-white/[0.08] px-3 py-2 font-medium">{field}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rules.map((rule, index) => {
                const fmt = formatMotorRuleDisplay(rule);
                return (
                <tr key={`${rule.rule_id}-${index}`} className="border-b border-white/[0.05] text-[#D8D3E0]">
                  <td className="px-3 py-3 font-semibold text-white">{rule.rule_id}</td>
                  <td className="px-3 py-3">{breakdown[rule.rule_id]?.weight ?? '—'}</td>
                  <td className="px-3 py-3">{fmt.status}</td>
                  <td className="px-3 py-3">{fmt.level}</td>
                  <td className="px-3 py-3">{breakdown[rule.rule_id]?.severity_multiplier == null ? '—' : Number(breakdown[rule.rule_id].severity_multiplier).toFixed(2)}</td>
                  <td className="px-3 py-3">{breakdown[rule.rule_id]?.deduction == null ? '—' : Number(breakdown[rule.rule_id].deduction).toFixed(2)}</td>
                  <td className="px-3 py-3">{rule.value ?? '—'}</td>
                  <td className="px-3 py-3">{rule.threshold ?? '—'}</td>
                  <td className="px-3 py-3">{fmt.reason}</td>
                  <td className="px-3 py-3">{rule.reason_code ?? '—'}</td>
                </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
