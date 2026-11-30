import React, { useEffect, useState } from 'react';
import Header from '../../components/layout/Header';
import { motorApi } from '../../services/motor_api';

const ruleNames = {
  R1: 'High ambient temperature',
  R2: 'High load plus high ambient',
  R3: 'Abnormal temperature rise rate',
  R4: 'Excess temperature under normal load',
  R5: 'Slow cooling',
  R6: 'Repeated abnormal thermal cycles',
  R7: 'Cumulative thermal stress',
};

export default function MotorRules() {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    motorApi.getConfig().then(setConfig).catch((err) => setError(err.message));
  }, []);

  if (error) {
    return <div className="gridguard-card p-6 text-red-400">{error}</div>;
  }
  if (!config) {
    return <div className="gridguard-card p-6 text-slate-400">Loading motor rule configuration...</div>;
  }

  return (
    <div className="space-y-6">
      <Header title="Motor Rules" subtitle="Thresholds, inputs, and behavior for R1-R7" />
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {Object.keys(ruleNames).map((ruleId) => (
          <article key={ruleId} className="gridguard-card p-5 space-y-2">
            <h3 className="font-bold text-white">{ruleId} — {ruleNames[ruleId]}</h3>
            <p className="text-xs text-slate-400">Threshold values loaded from the motor configuration.</p>
            <pre className="overflow-auto rounded-lg bg-slate-950 p-3 text-xs text-cyan-300">
              {JSON.stringify(config.rules?.[ruleId] || {}, null, 2)}
            </pre>
          </article>
        ))}
        <article className="gridguard-card p-5 space-y-2 md:col-span-2">
          <h3 className="font-bold text-white">Protective override</h3>
          <pre className="overflow-auto rounded-lg bg-slate-950 p-3 text-xs text-red-300">
            {JSON.stringify(config.protective || {}, null, 2)}
          </pre>
        </article>
      </div>
    </div>
  );
}
