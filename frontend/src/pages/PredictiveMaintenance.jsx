import React, { useState, useEffect } from 'react';
import { Calendar, Check, X } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import TransformerAnomalyFrame from '../components/TransformerAnomalyFrame';

import { useActiveReplay } from '../context/ActiveReplayContext';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';

export default function PredictiveMaintenance({ onMenuClick }) {
  const {
    sampleMode,
    selectedAsset,
    selectedAssetId,
    maintenanceActions,
    toggleMaintenanceAction,
    maintenanceLogs,
    addMaintenanceLog,
    scheduledInspection,
    setScheduledInspection,
  } = useSampleData();
  const replay = useActiveReplay();

  const [liveData, setLiveData] = useState(null);
  const [liveError, setLiveError] = useState('');
  const [liveDoneMap, setLiveDoneMap] = useState({});
  const [showScheduleModal, setShowScheduleModal] = useState(false);
  const [showLogModal, setShowLogModal] = useState(false);
  const [scheduleDate, setScheduleDate] = useState('2026-12-05');
  const [logForm, setLogForm] = useState({ technician: 'Operator', notes: '' });

  useEffect(() => {
    if (sampleMode) {
      setLiveError('');
      return;
    }
    if (selectedAsset.type !== 'Transformer') {
      setLiveData(null);
      setLiveError('Predictive maintenance API currently evaluates Transformer assets.');
      return;
    }
    if (replay?.activeRunId) {
      setLiveError('');
      return undefined;
    }
    let active = true;
    const load = () => {
      api.getMaintenanceRecommendations(selectedAssetId)
        .then((res) => {
          if (active) {
            setLiveData(res);
            setLiveError('');
          }
        })
        .catch((err) => {
          if (active) {
            setLiveData(null);
            setLiveError(err.message || 'Maintenance data unavailable from backend.');
          }
        });
    };
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [replay?.activeRunId, sampleMode, selectedAsset.type, selectedAssetId]);

  const replayMaintenance = !sampleMode && replay?.activeRunId && replay?.derived && selectedAsset.type === 'Transformer'
    ? {
        risk_score: replay.derived.riskScore,
        health_score: replay.derived.healthScore,
        risk_category: replay.derived.riskCategory,
        reasons: replay.derived.activeAlerts.length
          ? replay.derived.activeAlerts.map((a) => a.message)
          : [`Replay ${replay.activeCaseId}: parameters within nominal limits.`],
        recommended_actions: replay.derived.riskCategory === 'CRITICAL' || replay.derived.riskCategory === 'HIGH'
          ? ['Inspect transformer thermal and cooling conditions.', 'Review active replay alerts and Layer 3 incidents.']
          : ['Continue standard routine telemetry monitoring.'],
        suggested_timeframe: replay.derived.riskCategory === 'CRITICAL'
          ? 'Immediate (Within 24 Hours)'
          : replay.derived.riskCategory === 'HIGH'
            ? 'Within 3 Days'
            : replay.derived.riskCategory === 'MEDIUM'
              ? 'Within 7 Days'
              : 'Routine (Next 30 Days)',
      }
    : null;
  const activeLive = sampleMode ? null : (replayMaintenance || liveData);
  const riskPct = sampleMode ? (selectedAsset.risk ?? 80) : (activeLive?.risk_score ?? 0);
  const healthScore = sampleMode ? (selectedAsset.healthScore ?? 20) : (activeLive?.health_score ?? 0);
  const statusLabel = activeLive?.risk_category
    ? activeLive.risk_category.charAt(0) + activeLive.risk_category.slice(1).toLowerCase()
    : (riskPct >= 70 ? 'Critical' : riskPct >= 40 ? 'High' : riskPct >= 20 ? 'Medium' : 'Low');
  const displayedActions = sampleMode
    ? maintenanceActions
    : (activeLive?.recommended_actions || []).map((label, idx) => {
        const id = `live-${selectedAssetId}-${idx}`;
        const priority =
          activeLive?.risk_category === 'CRITICAL' || activeLive?.risk_category === 'HIGH'
            ? 'Urgent'
            : activeLive?.risk_category === 'MEDIUM'
            ? 'Soon'
            : 'Ongoing';
        return { id, label, priority, done: Boolean(liveDoneMap[id]) };
      });
  const doneCount = displayedActions.filter((a) => a.done).length;
  const handleToggleAction = (id) => {
    if (sampleMode) {
      toggleMaintenanceAction(id);
    } else {
      setLiveDoneMap((prev) => ({ ...prev, [id]: !prev[id] }));
    }
  };

  // Donut Gauge Math
  const radius = 50;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (Math.min(100, Math.max(0, riskPct)) / 100) * circumference;
  const ringColor = riskPct >= 70 ? '#E5808A' : riskPct >= 40 ? '#D9A75A' : '#6FCF97';

  const reasons = sampleMode
    ? [
        { badge: 'T', text: 'High transformer temperature', tone: 'coral' },
        { badge: '~', text: 'Increased vibration level', tone: 'amber' },
        { badge: 'S', text: 'High thermal stress from El Niño conditions', tone: 'amber' },
      ]
    : (activeLive?.reasons?.length
        ? activeLive.reasons.map((r, i) => ({ badge: ['T', '~', 'S'][i % 3], text: r }))
        : []);

  const handleScheduleSubmit = (e) => {
    e.preventDefault();
    setScheduledInspection({ assetId: selectedAssetId, date: scheduleDate });
    setShowScheduleModal(false);
  };

  const handleLogSubmit = (e) => {
    e.preventDefault();
    if (!logForm.notes.trim()) return;
    addMaintenanceLog(logForm);
    setLogForm({ technician: 'Operator', notes: '' });
    setShowLogModal(false);
  };

  return (
    <TransformerAnomalyFrame>
    <div className="space-y-5">
      <TopBar
        titleWhite="Predictive"
        titleAccent="Maintenance"
        subtitle={`What to check on ${selectedAssetId}, why, and by when`}
        onMenuClick={onMenuClick}
      />

      {/* Top 3-Column Grid */}
      {!sampleMode && liveError && (
        <div role="alert" className="gg-card border-l-4 border-amber-400 p-4 text-sm text-amber-200">
          {liveError}
        </div>
      )}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Maintenance Risk Ring (4 cols) */}
        <div className="lg:col-span-4 gg-card-glow-plum p-5 flex flex-col justify-between items-center text-center min-h-[250px]">
          <span className="text-[13.5px] font-medium text-[#E9E4F0] self-start">
            Maintenance risk
          </span>

          <div className="relative w-36 h-36 flex items-center justify-center my-2">
            <svg className="w-full h-full -rotate-90" viewBox="0 0 120 120">
              <circle
                cx="60"
                cy="60"
                r={radius}
                fill="none"
                stroke="rgba(255,255,255,0.08)"
                strokeWidth="12"
              />
              <circle
                cx="60"
                cy="60"
                r={radius}
                fill="none"
                stroke={ringColor}
                strokeWidth="12"
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={offset}
                className="transition-all duration-700 ease-out"
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-[26px] font-semibold text-white leading-none tabular-nums">
                {riskPct}%
              </span>
              <span
                className={`text-[12px] font-medium mt-1 ${
                  riskPct >= 70 ? 'text-[#E5808A]' : riskPct >= 40 ? 'text-[#D9A75A]' : 'text-[#6FCF97]'
                }`}
              >
                {statusLabel}
              </span>
            </div>
          </div>

          <p className="text-[12px] text-[#8E8999]">
            Health score {Math.round(healthScore)} / 100
          </p>
        </div>

        {/* Why Card (5 cols) */}
        <div className="lg:col-span-5 gg-card p-5 flex flex-col justify-between">
          <h3 className="text-[13.5px] font-medium text-[#E9E4F0] mb-3">Why</h3>
          <div className="space-y-3 flex-1 flex flex-col justify-center">
            {reasons.map((item, idx) => (
              <div
                key={idx}
                className="gg-card-inner px-4 py-3 flex items-center gap-3.5"
              >
                <span
                  className={`w-7 h-7 rounded-full flex items-center justify-center text-[11px] font-semibold shrink-0 ${
                    item.tone === 'coral'
                      ? 'bg-[#E5808A]/15 text-[#E5808A]'
                      : 'bg-[#D9A75A]/15 text-[#D9A75A]'
                  }`}
                >
                  {item.badge}
                </span>
                <span className="text-[12.5px] text-[#E6E1EE]">{item.text}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Next Inspection Card (3 cols) */}
        <div className="lg:col-span-3 gg-card-glow-bottom p-5 flex flex-col justify-between">
          <div>
            <span className="text-[13.5px] font-medium text-[#E9E4F0]">Next inspection</span>
            <div className="w-10 h-10 rounded-xl bg-[#C8A6DC]/12 border border-[#C8A6DC]/25 flex items-center justify-center text-[#C8A6DC] mt-4">
              <Calendar className="w-4 h-4" />
            </div>
            <p className="text-[24px] font-semibold text-white mt-4 leading-tight">
              {scheduledInspection
                ? scheduledInspection.date
                : activeLive?.suggested_timeframe || `Within ${selectedAsset.nextInspectionDays || 3} days`}
            </p>
            <p className="text-[11.5px] text-[#8E8999] mt-2 leading-relaxed">
              {scheduledInspection
                ? `Inspection scheduled for ${scheduledInspection.assetId}`
                : 'Set by the risk level: critical means inspect urgently'}
            </p>
          </div>

          <button
            onClick={() => setShowScheduleModal(true)}
            className="w-full py-2.5 px-4 rounded-full text-[12.5px] gg-btn-primary mt-5 cursor-pointer"
          >
            {scheduledInspection ? 'Reschedule inspection' : 'Schedule inspection'}
          </button>
        </div>
      </div>

      {/* Middle 2-Column Grid: Recommended Actions + Risk Levels */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Recommended Actions Checklist (7 cols) */}
        <div className="lg:col-span-7 gg-card p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-[14px] font-medium text-[#E9E4F0]">Recommended actions</h3>
            <span className="text-[12px] text-[#8E8999] tabular-nums">
              {doneCount} of {displayedActions.length} done
            </span>
          </div>

          <div className="space-y-2.5">
            {displayedActions.length === 0 ? (
              <p className="text-[12.5px] text-[#8E8999] py-4">No backend maintenance actions available for this asset.</p>
            ) : (
            displayedActions.map((act) => {
              const badgeClass =
                act.priority === 'Urgent'
                  ? 'gg-badge-critical'
                  : act.priority === 'Soon'
                  ? 'gg-badge-warning'
                  : 'gg-badge-neutral';
              return (
                <button
                  key={act.id}
                  onClick={() => handleToggleAction(act.id)}
                  className="w-full gg-card-inner px-4 py-3 flex items-center justify-between gap-3 hover:border-white/20 transition-colors cursor-pointer text-left"
                >
                  <div className="flex items-center gap-3">
                    <span
                      className={`w-4 h-4 rounded-[4px] flex items-center justify-center border transition-colors ${
                        act.done
                          ? 'bg-[#C8A6DC] border-[#C8A6DC] text-[#141019]'
                          : 'bg-white border-white/80 text-transparent'
                      }`}
                    >
                      <Check className="w-3 h-3 stroke-[3]" />
                    </span>
                    <span
                      className={`text-[12.5px] ${
                        act.done ? 'text-[#8E8999] line-through' : 'text-white'
                      }`}
                    >
                      {act.label}
                    </span>
                  </div>
                  <span className={`px-2.5 py-0.5 rounded-full text-[10.5px] font-medium ${badgeClass}`}>
                    {act.priority}
                  </span>
                </button>
              );
            })
            )}
          </div>
        </div>

        {/* Risk Levels Legend (5 cols) */}
        <div className="lg:col-span-5 gg-card p-5">
          <h3 className="text-[14px] font-medium text-[#E9E4F0] mb-4">Risk levels</h3>
          <div className="space-y-3.5 text-[12px]">
            {[
              { tag: 'LOW', badge: 'gg-badge-normal', range: 'Health 80–100', action: 'routine checks' },
              { tag: 'MEDIUM', badge: 'gg-badge-warning', range: 'Health 60–80', action: 'watch closely' },
              { tag: 'HIGH', badge: 'gg-badge-critical', range: 'Health 30–60', action: 'maintain soon' },
              { tag: 'CRITICAL', badge: 'gg-badge-critical', range: 'Health under 30', action: 'act now' },
            ].map((row) => (
              <div key={row.tag} className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <span className={`w-20 text-center py-0.5 rounded-full text-[10.5px] font-medium ${row.badge}`}>
                    {row.tag}
                  </span>
                  <span className="text-[#E6E1EE]">{row.range}</span>
                </div>
                <span className="text-[#8E8999]">{row.action}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Bottom Maintenance Log */}
      <div className="gg-card p-5 flex flex-col gap-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h3 className="text-[14px] font-medium text-[#E9E4F0]">Maintenance log</h3>
            {maintenanceLogs.length === 0 && (
              <p className="text-[12px] text-[#8E8999] mt-1">
                No maintenance logged yet. Record each inspection so the risk history makes sense.
              </p>
            )}
          </div>
          <button
            onClick={() => setShowLogModal(true)}
            className="px-4 py-2 rounded-full text-[12px] font-medium gg-pill-outline shrink-0 cursor-pointer"
          >
            Log maintenance
          </button>
        </div>

        {maintenanceLogs.length > 0 && (
          <div className="divide-y divide-white/[0.06] pt-2">
            {maintenanceLogs.map((entry) => (
              <div key={entry.id} className="py-2.5 flex items-center justify-between gap-4 text-[12px]">
                <div>
                  <span className="font-medium text-white">{entry.assetId}</span>
                  <span className="text-[#8E8999]"> · {entry.notes}</span>
                </div>
                <span className="text-[#8E8999] shrink-0">
                  {entry.technician} · {entry.date}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Schedule Modal */}
      {showScheduleModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="gg-card-glow-plum w-full max-w-sm p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-[15.5px] font-medium text-white">Schedule inspection</h3>
              <button onClick={() => setShowScheduleModal(false)} className="text-[#8E8999] hover:text-white cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleScheduleSubmit} className="space-y-4">
              <div>
                <label className="block text-[12px] text-[#A6A0B2] mb-1.5">Inspection date ({selectedAssetId})</label>
                <input
                  type="date"
                  value={scheduleDate}
                  onChange={(e) => setScheduleDate(e.target.value)}
                  className="w-full px-3.5 py-2 rounded-xl bg-[#0B080E] border border-white/10 text-[13px] text-white"
                  required
                />
              </div>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setShowScheduleModal(false)} className="px-4 py-2 rounded-full text-[12px] gg-pill-outline cursor-pointer">
                  Cancel
                </button>
                <button type="submit" className="px-5 py-2 rounded-full text-[12px] gg-btn-primary cursor-pointer">
                  Confirm
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Log Maintenance Modal */}
      {showLogModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="gg-card-glow-plum w-full max-w-md p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-[15.5px] font-medium text-white">Log maintenance record</h3>
              <button onClick={() => setShowLogModal(false)} className="text-[#8E8999] hover:text-white cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleLogSubmit} className="space-y-3.5">
              <div>
                <label className="block text-[12px] text-[#A6A0B2] mb-1.5">Technician</label>
                <input
                  type="text"
                  value={logForm.technician}
                  onChange={(e) => setLogForm({ ...logForm, technician: e.target.value })}
                  className="w-full px-3.5 py-2 rounded-xl bg-[#0B080E] border border-white/10 text-[13px] text-white"
                />
              </div>
              <div>
                <label className="block text-[12px] text-[#A6A0B2] mb-1.5">Inspection notes</label>
                <textarea
                  rows={3}
                  placeholder="e.g. Checked transformer oil dielectric & radiator fans"
                  value={logForm.notes}
                  onChange={(e) => setLogForm({ ...logForm, notes: e.target.value })}
                  className="w-full px-3.5 py-2 rounded-xl bg-[#0B080E] border border-white/10 text-[13px] text-white"
                  required
                />
              </div>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setShowLogModal(false)} className="px-4 py-2 rounded-full text-[12px] gg-pill-outline cursor-pointer">
                  Cancel
                </button>
                <button type="submit" className="px-5 py-2 rounded-full text-[12px] gg-btn-primary cursor-pointer">
                  Save log
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
    </TransformerAnomalyFrame>
  );
}
