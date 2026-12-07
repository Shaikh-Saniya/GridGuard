import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import { Plus, X, Check } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';

export default function Dashboard({ onMenuClick }) {
  const navigate = useNavigate();
  const {
    sampleMode,
    assets,
    setSelectedAssetId,
    alerts,
    healthTrends,
    simulateTelemetryTick,
    addAsset,
  } = useSampleData();

  const [assetFilter, setAssetFilter] = useState('All assets');
  const [trendRange, setTrendRange] = useState('7 d');
  const [showAddModal, setShowAddModal] = useState(false);
  const [newAssetForm, setNewAssetForm] = useState({ id: '', type: 'Transformer', source: 'dataset' });
  const [simToast, setSimToast] = useState('');
  const [liveSummary, setLiveSummary] = useState(null);

  useEffect(() => {
    if (sampleMode) return;
    let active = true;
    api.getDashboardSummary('TX-101', trendRange === '24 h' ? '24 Hours' : trendRange === '30 d' ? '30 Days' : '7 Days')
      .then((res) => { if (active) setLiveSummary(res); })
      .catch(() => { if (active) setLiveSummary(null); });
    return () => { active = false; };
  }, [sampleMode, trendRange]);

  const effectiveSummary = sampleMode ? null : liveSummary;

  const filteredAssets = assets.filter((a) => {
    if (assetFilter === 'Transformers') return a.type === 'Transformer';
    if (assetFilter === 'Motors') return a.type === 'Motor';
    return true;
  });

  const criticalAssets = assets.filter((a) => a.status === 'Critical');
  const openAlerts = alerts.filter((a) => !a.acknowledged);
  const criticalAlertsCount = openAlerts.filter((a) => a.severity === 'CRITICAL').length;
  const chartData = healthTrends[trendRange] || healthTrends['7 d'];

  const handleSimulate = async () => {
    if (!sampleMode) {
      await api.triggerSimulateTick('TX-101').catch(() => null);
    }
    simulateTelemetryTick('TX-101');
    setSimToast('Telemetry tick ingested for TX-101');
    setTimeout(() => setSimToast(''), 2500);
  };

  const handleDownloadDaily = () => {
    if (!sampleMode) {
      window.open(api.getStandardDownloadUrl('daily'), '_blank');
      return;
    }
    // Generate clean CSV/text report blob in sample mode so button always works offline
    const tx = assets.find((a) => a.id === 'TX-101') || assets[0];
    const motor = assets.find((a) => a.id === 'MOTOR-01');
    const lines = [
      'GridGuard AI - Daily Asset Health Report',
      `Generated: ${new Date().toLocaleString()}`,
      '',
      `Asset,${tx.id},Status,${tx.status},Risk,${tx.risk}%,Temp,${tx.temperature} C,AI,${tx.aiLabel}`,
      motor ? `Asset,${motor.id},Status,${motor.status},Risk,${motor.risk}%,Temp,${motor.temperature} C,AI,${motor.aiLabel}` : '',
    ].join('\n');
    const blob = new Blob([lines], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'GridGuard_Daily_Report.csv';
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleCreateAsset = (e) => {
    e.preventDefault();
    if (!newAssetForm.id.trim()) return;
    const ok = addAsset(newAssetForm);
    if (ok) {
      setNewAssetForm({ id: '', type: 'Transformer', source: 'dataset' });
      setShowAddModal(false);
    }
  };

  const needsRatio = assets.length > 0 ? (criticalAssets.length / assets.length) * 100 : 0;

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Welcome back,"
        titleAccent="Operator"
        subtitle="Here is the health of every asset you monitor"
        onMenuClick={onMenuClick}
        showBell
      />

      {/* Filter Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          {['All assets', 'Transformers', 'Motors'].map((tab) => (
            <button
              key={tab}
              onClick={() => setAssetFilter(tab)}
              className={`px-4 py-1.5 rounded-full text-[12.5px] font-medium transition-all cursor-pointer ${
                assetFilter === tab
                  ? 'gg-pill-active-soft text-white'
                  : 'gg-pill-outline text-[#A6A0B2]'
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        {simToast && (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11.5px] gg-badge-normal">
            <Check className="w-3.5 h-3.5" />
            {simToast}
          </span>
        )}
      </div>

      {/* Top Grid: Left Summary Column + Right My Assets */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left Summary Column (4 cols) */}
        <div className="lg:col-span-4 flex flex-col gap-4">
          {/* Needs Attention */}
          <div className="gg-card-glow-plum p-5 flex flex-col justify-between min-h-[164px]">
            <div className="flex items-center justify-between">
              <span className="text-[13.5px] font-medium text-[#E9E4F0]">Needs attention</span>
              <span className="px-3 py-0.5 rounded-full text-[11px] bg-white/[0.05] border border-white/15 text-[#D8D2E2]">
                Now
              </span>
            </div>

            <div className="my-3">
              <div className="flex items-baseline gap-2">
                <span className="text-[36px] font-semibold text-white leading-none tabular-nums">
                  {criticalAssets.length}
                </span>
                <span className="text-[13.5px] text-[#B9B3C4]">
                  of {assets.length} assets
                </span>
              </div>
            </div>

            <div className="space-y-2.5">
              {/* Segmented Coral / Mint Status Bar */}
              <div className="w-full h-[6px] rounded-full bg-[#6FCF97] overflow-hidden flex">
                <div
                  className="h-full bg-[#E5808A] transition-all duration-500"
                  style={{ width: `${Math.max(needsRatio, criticalAssets.length > 0 ? 48 : 0)}%` }}
                />
              </div>
              <p className="text-[11.5px] text-[#9A94A6]">
                {assets.map((a) => `${a.id} ${a.status.toLowerCase()}`).join(' · ')}
              </p>
            </div>
          </div>

          {/* Bottom 2 Mini KPI Cards */}
          <div className="grid grid-cols-2 gap-4">
            <div className="gg-card p-5 flex flex-col justify-between min-h-[118px]">
              <span className="text-[12.5px] text-[#B3ADC0]">Active alerts</span>
              <div className="mt-2">
                <p className="text-[28px] font-semibold text-white leading-none tabular-nums">
                  {effectiveSummary?.active_alerts_count ?? openAlerts.length}
                </p>
                <p className="text-[11.5px] text-[#E5808A] mt-2">
                  {criticalAlertsCount} critical
                </p>
              </div>
            </div>

            <div className="gg-card p-5 flex flex-col justify-between min-h-[118px]">
              <span className="text-[12.5px] text-[#B3ADC0]">Next inspection</span>
              <div className="mt-2">
                <p className="text-[28px] font-semibold text-white leading-none tabular-nums">
                  {assets[0]?.nextInspectionDays ?? 3} days
                </p>
                <p className="text-[11.5px] text-[#D9A75A] mt-2">
                  {assets[0]?.id || 'TX-101'}
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* Right Column: My Assets (8 cols) */}
        <div className="lg:col-span-8 gg-card p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-[14.5px] font-medium text-[#E9E4F0]">My assets</h2>
            <button
              onClick={() => navigate('/live-monitoring')}
              className="px-3.5 py-1 rounded-full text-[11.5px] gg-pill-outline cursor-pointer"
            >
              See all
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3.5 flex-1">
            {filteredAssets.map((asset) => {
              const isCrit = asset.status === 'Critical';
              const displayTemp =
                !sampleMode && asset.id === 'TX-101' && effectiveSummary?.temperature != null
                  ? effectiveSummary.temperature
                  : asset.temperature;
              const displayRisk =
                !sampleMode && asset.id === 'TX-101' && effectiveSummary?.health_score != null
                  ? Math.round(100 - effectiveSummary.health_score)
                  : asset.risk;

              return (
                <div
                  key={asset.id}
                  onClick={() => {
                    setSelectedAssetId(asset.id);
                    navigate('/live-monitoring');
                  }}
                  className={`rounded-2xl p-4 border transition-all cursor-pointer flex flex-col justify-between min-h-[210px] ${
                    isCrit
                      ? 'bg-[#171119] border-[#E5808A]/25 hover:border-[#E5808A]/50'
                      : 'bg-[#141118] border-white/[0.08] hover:border-[#6FCF97]/40'
                  }`}
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[14px] font-semibold text-white tracking-tight">
                        {asset.id}
                      </span>
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[10.5px] font-medium ${
                          isCrit ? 'gg-badge-critical' : 'gg-badge-normal'
                        }`}
                      >
                        {asset.status}
                      </span>
                    </div>
                    <p className="text-[11.5px] text-[#8E8999] mt-1">{asset.subtitle}</p>
                  </div>

                  <div className="space-y-2.5 mt-5 text-[12px]">
                    <div className="flex items-center justify-between">
                      <span className="text-[#8E8999]">Risk</span>
                      <span className="text-white font-medium tabular-nums">{displayRisk}%</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[#8E8999]">{asset.tempLabel}</span>
                      <span className="text-white font-medium tabular-nums">{displayTemp} °C</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[#8E8999]">AI</span>
                      <span
                        className={`font-medium ${
                          asset.aiLabel === 'Anomaly' ? 'text-[#E5808A]' : 'text-[#6FCF97]'
                        }`}
                      >
                        {asset.aiLabel}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}

            {/* Add asset dashed card */}
            <button
              onClick={() => setShowAddModal(true)}
              className="rounded-2xl p-4 border border-dashed border-white/[0.15] hover:border-[#C8A6DC]/50 hover:bg-white/[0.02] transition-all flex flex-col items-center justify-center gap-2 min-h-[210px] text-[#A6A0B2] hover:text-white cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              <span className="text-[12.5px] font-medium">Add asset</span>
            </button>
          </div>
        </div>
      </div>

      {/* Middle Full-Width Health Score Trend Chart */}
      <div className="gg-card p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <div>
            <h2 className="text-[14.5px] font-medium text-[#E9E4F0]">Health score trend</h2>
            <div className="flex items-center gap-4 mt-1.5 text-[11.5px] text-[#A6A0B2]">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 h-[2px] bg-[#C8A6DC] inline-block rounded-full" />
                TX-101
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 h-[2px] bg-[#6FCF97] inline-block rounded-full" />
                MOTOR-01
              </span>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {['24 h', '7 d', '30 d'].map((r) => (
              <button
                key={r}
                onClick={() => setTrendRange(r)}
                className={`px-3 py-1 rounded-full text-[11.5px] font-medium transition-all cursor-pointer ${
                  trendRange === r ? 'gg-pill-active-soft' : 'gg-pill-outline text-[#9B95A6]'
                }`}
              >
                {r}
              </button>
            ))}
          </div>
        </div>

        <div className="relative h-56 w-full">
          <span className="absolute right-4 top-2 z-10 text-[11px] text-[#6FCF97] pointer-events-none">
            Low risk
          </span>
          <span className="absolute right-4 bottom-8 z-10 text-[11px] text-[#E5808A] pointer-events-none">
            Critical
          </span>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={chartData} margin={{ top: 10, right: 12, left: -24, bottom: 0 }}>
              <defs>
                <linearGradient id="txGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#C8A6DC" stopOpacity={0.28} />
                  <stop offset="95%" stopColor="#C8A6DC" stopOpacity={0.02} />
                </linearGradient>
                <linearGradient id="motorGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#6FCF97" stopOpacity={0.14} />
                  <stop offset="95%" stopColor="#6FCF97" stopOpacity={0.0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
              <XAxis
                dataKey="label"
                stroke="#7B7587"
                fontSize={11}
                tickLine={false}
                axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
              />
              <YAxis
                domain={[0, 100]}
                ticks={[0, 50, 100]}
                stroke="#7B7587"
                fontSize={11}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#17131D',
                  borderColor: 'rgba(200,166,220,0.25)',
                  borderRadius: '12px',
                  color: '#F3F0F7',
                  fontSize: '12px',
                }}
              />
              <Area
                type="monotone"
                dataKey="motor01"
                name="MOTOR-01"
                stroke="#6FCF97"
                strokeWidth={2}
                fill="url(#motorGrad)"
              />
              <Area
                type="monotone"
                dataKey="tx101"
                name="TX-101"
                stroke="#E8C6F5"
                strokeWidth={2.2}
                fill="url(#txGrad)"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Bottom 2-Column Section: Latest Alerts + Quick Actions */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Latest Alerts (8 cols) */}
        <div className="lg:col-span-8 gg-card p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-[14.5px] font-medium text-[#E9E4F0]">Latest alerts</h2>
            <button
              onClick={() => navigate('/alerts-reports')}
              className="text-[12px] text-[#C8A6DC] hover:underline cursor-pointer"
            >
              View all
            </button>
          </div>

          <div className="divide-y divide-white/[0.05]">
            {alerts.slice(0, 3).map((alert) => {
              const dotColor =
                alert.severity === 'CRITICAL'
                  ? 'bg-[#E5808A]'
                  : alert.severity === 'HIGH'
                  ? 'bg-[#E5808A]'
                  : 'bg-[#D9A75A]';
              return (
                <div
                  key={alert.id}
                  onClick={() => navigate('/alerts-reports')}
                  className="py-3.5 first:pt-1 last:pb-1 flex items-center justify-between gap-4 cursor-pointer hover:bg-white/[0.015] -mx-2 px-2 rounded-lg transition-colors"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <span className={`w-2 h-2 rounded-full shrink-0 ${dotColor}`} />
                    <p className="text-[12.5px] text-[#DED9E6] truncate">
                      <span className="font-medium text-white">{alert.title}</span>
                      <span className="text-[#8E8999]"> · {alert.message.replace('Transformer temperature', alert.transformer_id).replace('Vibration level is', `${alert.transformer_id} at`).replace('Thermal stress index is', 'index')}</span>
                    </p>
                  </div>
                  <span className="text-[11.5px] text-[#8E8999] shrink-0 tabular-nums">
                    {alert.time}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Quick Actions (4 cols) */}
        <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
          <h2 className="text-[14.5px] font-medium text-[#E9E4F0] mb-4">Quick actions</h2>
          <div className="space-y-2.5">
            <button
              onClick={handleSimulate}
              className="w-full py-2.5 px-4 rounded-full text-[12.5px] font-medium gg-pill-outline cursor-pointer"
            >
              Simulate telemetry
            </button>
            <button
              onClick={() => navigate('/simulation')}
              className="w-full py-2.5 px-4 rounded-full text-[12.5px] font-medium gg-pill-outline cursor-pointer"
            >
              Start demo conditions
            </button>
            <button
              onClick={handleDownloadDaily}
              className="w-full py-2.5 px-4 rounded-full text-[12.5px] gg-btn-primary cursor-pointer"
            >
              Download daily report
            </button>
          </div>
        </div>
      </div>

      {/* Add Asset Modal */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="gg-card-glow-plum w-full max-w-md p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-[16px] font-medium text-white">Add monitored asset</h3>
              <button
                onClick={() => setShowAddModal(false)}
                className="p-1.5 rounded-full text-[#8E8999] hover:text-white cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreateAsset} className="space-y-3.5">
              <div>
                <label className="block text-[12px] text-[#A6A0B2] mb-1.5">Asset ID</label>
                <input
                  type="text"
                  placeholder="e.g. TX-102 or MOTOR-02"
                  value={newAssetForm.id}
                  onChange={(e) => setNewAssetForm({ ...newAssetForm, id: e.target.value })}
                  className="w-full px-3.5 py-2 rounded-xl bg-[#0B080E] border border-white/10 text-[13px] text-white focus:outline-none focus:border-[#C8A6DC]"
                  required
                />
              </div>
              <div>
                <label className="block text-[12px] text-[#A6A0B2] mb-1.5">Asset type</label>
                <select
                  value={newAssetForm.type}
                  onChange={(e) => setNewAssetForm({ ...newAssetForm, type: e.target.value })}
                  className="w-full px-3.5 py-2 rounded-xl bg-[#0B080E] border border-white/10 text-[13px] text-white focus:outline-none focus:border-[#C8A6DC]"
                >
                  <option value="Transformer">Transformer</option>
                  <option value="Motor">Motor</option>
                </select>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
                  className="px-4 py-2 rounded-full text-[12.5px] gg-pill-outline cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2 rounded-full text-[12.5px] gg-btn-primary cursor-pointer"
                >
                  Add asset
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
