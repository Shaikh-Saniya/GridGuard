import React, { useState, useEffect } from 'react';
import { AlertTriangle, Check, Download } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import { useActiveReplay } from '../context/ActiveReplayContext';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';

export default function AlertsReports({ onMenuClick }) {
  const { sampleMode, alerts, acknowledgeAlert, assets } = useSampleData();
  const replay = useActiveReplay();
  const [filter, setFilter] = useState('All');
  const [format, setFormat] = useState('PDF');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [liveAlerts, setLiveAlerts] = useState(null);
  const [alertsError, setAlertsError] = useState('');
  const [reportNotice, setReportNotice] = useState('');

  useEffect(() => {
    if (sampleMode) {
      setAlertsError('');
      return;
    }
    if (replay?.activeRunId) {
      setAlertsError('');
      return undefined;
    }
    let active = true;
    const load = () => {
      api.getAlerts()
        .then((res) => {
          if (active) {
            setLiveAlerts(Array.isArray(res) ? res : []);
            setAlertsError('');
          }
        })
        .catch((err) => {
          if (active) {
            setLiveAlerts([]);
            setAlertsError(err.message || 'Failed to load alerts from backend.');
          }
        });
    };
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [replay?.activeRunId, sampleMode]);

  const activeAlertsList = sampleMode
    ? alerts
    : (replay?.activeRunId && replay?.derived ? replay.derived.allAlerts : (liveAlerts ?? []));
  const openCount = activeAlertsList.filter((a) => !a.acknowledged).length;

  const filteredAlerts = activeAlertsList.filter((a) => {
    if (filter === 'Critical') return a.severity === 'CRITICAL';
    if (filter === 'High') return a.severity === 'HIGH';
    if (filter === 'Warning') return a.severity === 'WARNING';
    if (filter === 'Acknowledged') return Boolean(a.acknowledged);
    return true;
  });

  const handleAcknowledge = async (id) => {
    if (!sampleMode && liveAlerts) {
      await api.acknowledgeAlert(id).catch(() => null);
      setLiveAlerts((prev) => prev.map((a) => (a.id === id ? { ...a, acknowledged: true } : a)));
    }
    acknowledgeAlert(id);
  };

  const triggerDownload = (typeLabel) => {
    if (!sampleMode && format === 'PDF') {
      window.open(api.getStandardDownloadUrl(typeLabel.toLowerCase()), '_blank');
      return;
    }
    const rows = [
      `GridGuard AI ${typeLabel} Report (${format})`,
      `Range: ${fromDate || 'Last period'} to ${toDate || 'Today'}`,
      '',
      'Asset,Status,Risk,Temperature,AI',
      ...assets.map((a) => `${a.id},${a.status},${a.risk}%,${a.temperature} C,${a.aiLabel}`),
      '',
      'Alert,Severity,Asset,Message,Status',
      ...activeAlertsList.map((al) => `"${al.title}",${al.severity},${al.transformer_id},"${al.message}",${al.acknowledged ? 'Acknowledged' : 'Open'}`),
    ].join('\n');
    const blob = new Blob([rows], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `GridGuard_${typeLabel}_Report.${format.toLowerCase() === 'csv' ? 'csv' : 'txt'}`;
    a.click();
    URL.revokeObjectURL(url);
    setReportNotice(`${typeLabel} (${format}) downloaded`);
    setTimeout(() => setReportNotice(''), 2500);
  };

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Alerts &"
        titleAccent="Reports"
        subtitle="Every alert, with a 15-minute cooldown so the same alert never floods the list"
        onMenuClick={onMenuClick}
        rightContent={
          <span className="px-3.5 py-1 rounded-full text-[12px] bg-white/[0.04] border border-white/15 text-[#E5E0EE] tabular-nums">
            {openCount} open
          </span>
        }
      />

      {!sampleMode && alertsError && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-200">
          Backend alerts unavailable: {alertsError}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Column: Filterable Alerts List (8 cols) */}
        <div className="lg:col-span-8 gg-card p-5 space-y-4">
          {/* Filter Pills */}
          <div className="flex flex-wrap items-center gap-2">
            {['All', 'Critical', 'High', 'Warning', 'Acknowledged'].map((tab) => (
              <button
                key={tab}
                onClick={() => setFilter(tab)}
                className={`px-4 py-1.5 rounded-full text-[12px] font-medium transition-all cursor-pointer ${
                  filter === tab
                    ? 'gg-pill-active-soft text-white'
                    : 'gg-pill-outline text-[#A6A0B2]'
                }`}
              >
                {tab}
              </button>
            ))}
          </div>

          {/* Alerts Rows */}
          <div className="space-y-3">
            {filteredAlerts.length > 0 ? (
              filteredAlerts.map((alert) => {
                const isCritOrHigh = alert.severity === 'CRITICAL' || alert.severity === 'HIGH';
                return (
                  <div
                    key={alert.id}
                    className={`rounded-2xl p-4 border flex items-center justify-between gap-4 transition-colors ${
                      isCritOrHigh
                        ? 'bg-[#171117] border-[#E5808A]/25'
                        : 'bg-[#151214] border-[#D9A75A]/22'
                    }`}
                  >
                    <div className="flex items-start gap-3.5 min-w-0">
                      <div
                        className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 mt-0.5 ${
                          isCritOrHigh
                            ? 'bg-[#E5808A]/14 text-[#E5808A]'
                            : 'bg-[#D9A75A]/14 text-[#D9A75A]'
                        }`}
                      >
                        <AlertTriangle className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-[13.5px] font-medium text-white">
                            {alert.title}
                          </span>
                          <span className="text-[11.5px] text-[#8E8999]">
                            · {alert.time || new Date(alert.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                          </span>
                        </div>
                        <p className="text-[12.5px] text-[#C5BFD1] mt-0.5 truncate">
                          {alert.message}
                        </p>
                        <p className="text-[11px] text-[#8E8999] mt-1">
                          {alert.date || new Date(alert.timestamp).toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' })} · {alert.transformer_id}
                        </p>
                      </div>
                    </div>

                    {!alert.acknowledged ? (
                      <button
                        onClick={() => handleAcknowledge(alert.id)}
                        className="px-4 py-1.5 rounded-full text-[12px] font-medium gg-pill-outline shrink-0 cursor-pointer"
                      >
                        Acknowledge
                      </button>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 text-[12px] text-[#6FCF97] font-medium shrink-0 pr-2">
                        <Check className="w-3.5 h-3.5" />
                        Acknowledged
                      </span>
                    )}
                  </div>
                );
              })
            ) : (
              <div className="py-12 text-center text-[12.5px] text-[#8E8999]">
                No alerts match the selected filter.
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Reports + Custom Report (4 cols) */}
        <div className="lg:col-span-4 space-y-4">
          {/* Reports Card */}
          <div className="gg-card p-5 space-y-3.5">
            <div className="flex items-center justify-between">
              <h3 className="text-[14px] font-medium text-[#E9E4F0]">Reports</h3>
              <div className="flex items-center gap-1.5">
                {['PDF', 'CSV'].map((fmt) => (
                  <button
                    key={fmt}
                    onClick={() => setFormat(fmt)}
                    className={`px-3 py-0.5 rounded-full text-[11px] font-medium transition-all cursor-pointer ${
                      format === fmt ? 'gg-pill-active-soft' : 'gg-pill-outline text-[#9B95A6]'
                    }`}
                  >
                    {fmt}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-2.5">
              {[
                { name: 'Daily report', sub: 'Last 24 hours', key: 'Daily' },
                { name: 'Weekly report', sub: 'Last 7 days', key: 'Weekly' },
                { name: 'Monthly report', sub: 'Last 30 days', key: 'Monthly' },
              ].map((rep) => (
                <div
                  key={rep.key}
                  className="gg-card-inner px-4 py-3 flex items-center justify-between gap-3"
                >
                  <div>
                    <p className="text-[13px] font-medium text-white">{rep.name}</p>
                    <p className="text-[11px] text-[#8E8999] mt-0.5">{rep.sub}</p>
                  </div>
                  <button
                    onClick={() => triggerDownload(rep.key)}
                    className="w-8 h-8 rounded-full border border-white/15 bg-white/[0.03] hover:border-[#C8A6DC]/50 flex items-center justify-center text-[#D8D2E2] hover:text-white transition-colors cursor-pointer"
                    title={`Download ${rep.name} (${format})`}
                  >
                    <Download className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Custom Report Card */}
          <div className="gg-card p-5 space-y-4">
            <h3 className="text-[14px] font-medium text-[#E9E4F0]">Custom report</h3>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-[#8E8999] mb-1.5">From</label>
                <input
                  type="date"
                  value={fromDate}
                  onChange={(e) => setFromDate(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-[#0B080E] border border-white/12 text-[12px] text-[#E6E1EE] focus:outline-none focus:border-[#C8A6DC]"
                />
              </div>
              <div>
                <label className="block text-[11px] text-[#8E8999] mb-1.5">To</label>
                <input
                  type="date"
                  value={toDate}
                  onChange={(e) => setToDate(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-[#0B080E] border border-white/12 text-[12px] text-[#E6E1EE] focus:outline-none focus:border-[#C8A6DC]"
                />
              </div>
            </div>

            <button
              onClick={() => triggerDownload('Custom')}
              className="w-full py-2.5 px-4 rounded-full text-[12.5px] gg-btn-primary cursor-pointer"
            >
              Generate report
            </button>

            {reportNotice && (
              <p className="text-[11.5px] text-[#6FCF97] text-center">{reportNotice}</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
