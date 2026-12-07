import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { motorApi } from '../services/motorApi';

const ruleNames = {
  R1: 'High ambient temperature',
  R2: 'High load plus high ambient',
  R3: 'Abnormal temperature rise rate',
  R4: 'Excess temperature under normal load',
  R5: 'Slow cooling',
  R6: 'Repeated abnormal thermal cycles',
  R7: 'Cumulative thermal stress',
};

const thresholdRows = {
  R1: [
    { label: 'Ambient temperature', warning: 'warn_abs_C', critical: 'crit_abs_C', unit: '°C' },
    { label: 'Rise above baseline', warning: 'warn_delta_over_baseline_C', critical: 'crit_delta_over_baseline_C', unit: '°C' },
  ],
  R2: [
    { label: 'Ambient temperature', warning: 'ambient_warn_C', critical: 'ambient_crit_C', unit: '°C' },
    { label: 'Rated current', warning: 'current_warn_fraction_of_rated', critical: 'current_crit_fraction_of_rated', unit: '%', percent: true },
  ],
  R3: [{ label: 'Temperature rise rate', warning: 'warn_C_per_min', critical: 'crit_C_per_min', unit: '°C/min' }],
  R4: [
    { label: 'Temperature residual', warning: 'residual_warn_K', critical: 'residual_crit_K', unit: 'K' },
    { label: 'Normal load band', value: 'load_band_pct', unit: '%' },
    { label: 'Normal ambient band', value: 'ambient_band_pct', unit: '%' },
  ],
  R5: [{ label: 'Cooling time constant ratio', warning: 'warn_tau_ratio', critical: 'crit_tau_ratio', unit: 'x' }],
  R6: [{ label: 'Abnormal thermal cycles', warning: 'warn_count', critical: 'crit_count', unit: 'cycles' }],
  R7: [{ label: 'Cumulative thermal stress', warning: 'warn_degree_minutes', critical: 'crit_degree_minutes', unit: '°C·min' }],
};

function thresholdValue(value, percent) {
  if (value == null) return '—';
  return percent ? `${Number(value) * 100}%` : value;
}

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
            <div className="overflow-x-auto">
              <table className="w-full min-w-[400px] text-left text-xs">
                <thead className="text-slate-400">
                  <tr><th className="py-2 pr-3 font-medium">Metric</th><th className="py-2 pr-3 font-medium">Warning</th><th className="py-2 pr-3 font-medium">Critical</th><th className="py-2 font-medium">Unit</th></tr>
                </thead>
                <tbody>
                  {thresholdRows[ruleId].map((row) => {
                    const values = config.rules?.[ruleId] || {};
                    return (
                      <tr key={row.label} className="border-t border-slate-800">
                        <td className="py-2 pr-3 text-slate-300">{row.label}</td>
                        <td className="py-2 pr-3 font-semibold text-amber-300">{thresholdValue(row.warning ? values[row.warning] : values[row.value], row.percent)}</td>
                        <td className="py-2 pr-3 font-semibold text-red-300">{thresholdValue(row.critical ? values[row.critical] : null, row.percent)}</td>
                        <td className="py-2 text-slate-400">{row.unit}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </article>
        ))}
        <article className="gridguard-card p-5 space-y-2 md:col-span-2">
          <h3 className="font-bold text-white">Rule persistence</h3>
          <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-slate-300">
            <span>Warning after <strong className="text-amber-300">{config.rules?.persistence_warn_n ?? '—'}</strong> samples</span>
            <span>Critical after <strong className="text-red-300">{config.rules?.persistence_crit_n ?? '—'}</strong> samples</span>
            <span>Clear after <strong className="text-emerald-300">{config.rules?.clear_n ?? '—'}</strong> samples</span>
          </div>
        </article>
        <article className="gridguard-card p-5 space-y-2 md:col-span-2">
          <h3 className="font-bold text-white">Protective override</h3>
          <div className="grid grid-cols-1 gap-3 text-sm text-slate-300 sm:grid-cols-2">
            <p>Casing trip: <strong className="text-red-300">{config.protective?.casing_trip_C ?? '—'} °C</strong></p>
            <p>Current trip: <strong className="text-red-300">{config.protective?.current_trip_fraction_of_rated == null ? '—' : `${config.protective.current_trip_fraction_of_rated * 100}% rated`}</strong></p>
            <p>Voltage warning: <strong className="text-amber-300">{config.protective?.voltage_warning?.warn_pct ?? '—'}%</strong></p>
            <p>Voltage critical: <strong className="text-red-300">{config.protective?.voltage_warning?.crit_pct ?? '—'}%</strong></p>
          </div>
        </article>
      </div>
    </div>
  );
}
