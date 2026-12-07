import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

const RULE_DEFS = [
  { id: 'R1', name: 'High ambient temperature', detail: 'Flags elevated ambient air baseline around motor enclosure', threshold: 'Warn > 35 °C · Crit > 42 °C' },
  { id: 'R2', name: 'High load plus high ambient', detail: 'Combined current draw & heat stress derating rule', threshold: 'Warn > 80% load + 34 °C' },
  { id: 'R3', name: 'Abnormal temperature rise rate', detail: 'Detects steep ΔT/Δt slope during steady operation', threshold: 'Warn > 1.8 °C/min' },
  { id: 'R4', name: 'Excess temperature under normal load', detail: 'Indicates cooling blockage or bearing friction', threshold: 'ΔT > 16 °C at nominal A' },
  { id: 'R5', name: 'Slow cooling', detail: 'Monitors thermal decay curve after load drop', threshold: 'Decay < 0.4 °C/min' },
  { id: 'R6', name: 'Repeated abnormal thermal cycles', detail: 'Counts repeated thermal threshold excursions', threshold: '≥ 3 cycles / window' },
  { id: 'R7', name: 'Cumulative thermal stress', detail: 'Integrated insulation aging stress score', threshold: 'Index ≥ 0.70' },
];

export default function MotorRules({ onMenuClick }) {
  const navigate = useNavigate();
  const [config, setConfig] = useState(null);

  useEffect(() => {
    motorApi.getConfig().then(setConfig).catch(() => setConfig(null));
  }, []);

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Rules"
        subtitle="Protection thresholds and evaluation criteria for R1–R7 on MOTOR-01"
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

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {RULE_DEFS.map((rule) => (
          <div key={rule.id} className="gg-card p-5 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[14px] font-medium text-white">
                {rule.id} — {rule.name}
              </span>
              <span className="px-2.5 py-0.5 rounded-full text-[11px] gg-badge-normal">
                Active
              </span>
            </div>
            <p className="text-[12px] text-[#8E8999]">{rule.detail}</p>
            <div className="gg-card-inner px-3.5 py-2.5 text-[12px] text-[#C8A6DC]">
              {config?.rules?.[rule.id]
                ? JSON.stringify(config.rules[rule.id])
                : rule.threshold}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
