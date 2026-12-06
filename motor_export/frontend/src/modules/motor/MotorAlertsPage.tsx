import React, { useEffect, useState } from 'react';
import { useMotor } from '../../context/MotorContext';
import { MotorSourceBanner } from '../../components/motor/SourceBanner';
import { StatusBadge } from '../../components/StatusBadge';
import { motorApi } from '../../services/motorApi';
import type { MotorAlertRecord } from '../../types/motor';

export const MotorAlertsPage: React.FC = () => {
  const { motorId, source, refreshAll } = useMotor();
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [severityFilter, setSeverityFilter] = useState<string>('');
  const [alerts, setAlerts] = useState<MotorAlertRecord[]>([]);
  const [selectedAlert, setSelectedAlert] = useState<MotorAlertRecord | null>(null);

  const loadAlerts = async () => {
    const res = await motorApi.getAlerts({
      motor_id: motorId,
      source,
      status: statusFilter || undefined,
      severity: severityFilter || undefined,
      limit: 100,
    });
    setAlerts(res);
  };

  useEffect(() => {
    void loadAlerts();
  }, [motorId, source, statusFilter, severityFilter]);

  const handleAck = async (alertId: string) => {
    await motorApi.acknowledgeAlert(alertId);
    await loadAlerts();
    await refreshAll();
    if (selectedAlert?.id === alertId) {
      const detail = await motorApi.getAlertDetail(alertId);
      setSelectedAlert(detail);
    }
  };

  const openDetail = async (alertId: string) => {
    const detail = await motorApi.getAlertDetail(alertId);
    setSelectedAlert(detail);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-white">Motor Alerts &amp; Hit History</h1>
          <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
            Deduplicated motor rule warnings, critical escalations, watchdog alerts, and protective trips.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-[12px] text-slate-200"
          >
            <option value="">All Statuses</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="CLEARED">CLEARED</option>
          </select>
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded bg-[#0e1116] border border-[#2d3646] text-[12px] text-slate-200"
          >
            <option value="">All Severities</option>
            <option value="WARNING">WARNING</option>
            <option value="CRITICAL">CRITICAL</option>
          </select>
        </div>
      </div>

      <MotorSourceBanner />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">Alerts ({alerts.length})</h2>
          {alerts.length === 0 ? (
            <div className="text-[12.5px] text-[#98a2b3] py-6 text-center">No matching motor alerts.</div>
          ) : (
            <div className="space-y-2 max-h-[520px] overflow-y-auto">
              {alerts.map((al) => (
                <div
                  key={al.id}
                  onClick={() => void openDetail(al.id)}
                  className={`eng-subpanel p-3 cursor-pointer border transition-colors ${
                    selectedAlert?.id === al.id ? 'border-teal-500/50' : 'border-[#282f3d] hover:border-[#394357]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-medium text-white">
                      {al.alert_kind} · {al.rule_id || al.reason_code}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge label={al.severity} />
                      <StatusBadge label={al.status} />
                    </div>
                  </div>
                  <div className="text-[12px] text-slate-300 mt-1">{al.reason}</div>
                  <div className="flex items-center justify-between mt-2 text-[11px] text-[#98a2b3] mono-num">
                    <span>Hits: {al.hit_count} · Last seen: {al.last_seen_ts.slice(0, 19).replace('T', ' ')}</span>
                    {!al.acknowledged && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleAck(al.id);
                        }}
                        className="px-2 py-0.5 rounded bg-teal-500/15 border border-teal-500/35 text-teal-200 cursor-pointer"
                      >
                        Acknowledge
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-5 eng-panel p-4">
          <h2 className="text-[14px] font-medium text-white mb-3">Alert Evidence &amp; Hit History</h2>
          {!selectedAlert ? (
            <div className="text-[12.5px] text-[#98a2b3] py-8 text-center">
              Select an alert to inspect recorded hit history and telemetry evidence.
            </div>
          ) : (
            <div className="space-y-3 text-[12px]">
              <div className="eng-subpanel p-3 space-y-1">
                <div className="font-semibold text-white">{selectedAlert.reason}</div>
                <div className="text-[#98a2b3] mono-num">
                  Acknowledged: {selectedAlert.acknowledged ? 'Yes' : 'No'} · Auto-cleared: {selectedAlert.auto_cleared ? 'Yes' : 'No'}
                </div>
              </div>
              <div className="space-y-2 max-h-96 overflow-y-auto">
                {(selectedAlert.hit_history || []).map((hit, i) => (
                  <div key={i} className="eng-subpanel p-2.5 space-y-1">
                    <div className="flex justify-between">
                      <span className="mono-num text-white">{hit.event_ts.slice(0, 19).replace('T', ' ')}</span>
                      <StatusBadge label={hit.severity} />
                    </div>
                    <pre className="text-[11px] text-slate-300 mono-num overflow-x-auto">
                      {JSON.stringify(hit.evidence, null, 2)}
                    </pre>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
