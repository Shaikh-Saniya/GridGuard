import React, { useEffect, useState, useCallback } from 'react';
import { api } from '../services/api';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function MaintenancePage({ transformerId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setErr(null);
    api.getMaintenance(transformerId)
      .then(setData)
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [transformerId]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingState />;
  if (err) return <ErrorState message={err} onRetry={load} />;
  if (!data) return null;

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">Predictive Maintenance</h1>
        <p className="text-xs text-[#9b8ea8]">Maintenance recommendations based on AI analysis</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="gg-card p-6">
          <div className="text-xs text-[#9b8ea8]">Maintenance Risk</div>
          <div className="text-3xl font-semibold mt-2 text-rose-400">{data.risk_level}</div>
          <div className="text-sm text-[#b8adc2] mt-1">Risk score: {data.risk_score}%</div>
          <div className="text-xs text-[#9b8ea8] mt-4">Suggested timeframe: {data.suggested_timeframe}</div>
        </div>

        <div className="gg-card p-6">
          <h2 className="text-sm font-semibold mb-3">Recommended actions</h2>
          <ul className="space-y-2 text-xs text-[#e5dce9]">
            {(data.recommended_actions || []).map((a, i) => (
              <li key={i} className="p-2.5 rounded-lg bg-white/4 border border-white/5">{a}</li>
            ))}
          </ul>
        </div>
      </div>

      <div className="gg-card p-6">
        <h2 className="text-sm font-semibold mb-3">Rationale</h2>
        <ul className="list-disc list-inside space-y-1.5 text-xs text-[#b8adc2]">
          {(data.reasons || []).map((r, i) => <li key={i}>{r}</li>)}
        </ul>
      </div>
    </div>
  );
}
