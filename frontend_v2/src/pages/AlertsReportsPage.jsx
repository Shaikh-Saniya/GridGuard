import React, { useEffect, useState, useCallback } from 'react';
import { api } from '../services/api';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function AlertsReportsPage({ transformerId }) {
  const [alerts, setAlerts] = useState([]);
  const [reports, setReports] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setErr(null);
    Promise.all([api.getAlerts(transformerId), api.getReports()])
      .then(([a, r]) => {
        setAlerts(Array.isArray(a) ? a : []);
        setReports(Array.isArray(r) ? r : r?.reports || []);
      })
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [transformerId]);

  useEffect(() => {
    load();
  }, [load]);

  const handleAck = async (id) => {
    try {
      await api.acknowledgeAlert(id);
      load();
    } catch (e) {
      setErr(e.message);
    }
  };

  if (loading) return <LoadingState />;
  if (err) return <ErrorState message={err} onRetry={load} />;

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">Alerts &amp; Reports</h1>
        <p className="text-xs text-[#9b8ea8]">Active alerts and generated PDF/CSV reports</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="gg-card p-5 lg:col-span-2 space-y-3">
          <h2 className="text-sm font-semibold">Recent alerts ({alerts.length})</h2>
          {alerts.map((al) => (
            <div key={al.id} className="p-3 rounded-xl bg-white/4 border border-white/6 flex items-center justify-between gap-3">
              <div>
                <div className="text-xs font-semibold">{al.title || al.alert_type} · <span className="text-amber-300">{al.severity}</span></div>
                <div className="text-[11px] text-[#9b8ea8]">{al.message}</div>
              </div>
              {!al.acknowledged && (
                <button
                  onClick={() => handleAck(al.id)}
                  className="px-2.5 py-1 rounded-lg bg-[#d4b2d8]/20 text-[#d4b2d8] text-[11px] cursor-pointer"
                >
                  Acknowledge
                </button>
              )}
            </div>
          ))}
        </div>

        <div className="gg-card p-5 space-y-3">
          <h2 className="text-sm font-semibold">Reports</h2>
          {reports.map((rep) => (
            <div key={rep.id} className="p-3 rounded-xl bg-white/4 border border-white/6 text-xs flex items-center justify-between gap-2">
              <div>
                <div className="font-medium">{rep.title || rep.report_type}</div>
                <div className="text-[11px] text-[#9b8ea8]">{rep.created_at}</div>
              </div>
              <a
                href={`${import.meta.env.VITE_API_BASE_URL || '/api/v1'}/reports/${encodeURIComponent(rep.id)}/download`}
                className="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/15 text-[11px] text-[#d4b2d8]"
              >
                Download
              </a>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
