import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, Clock3, Gauge, Thermometer, Zap } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import TopBar from '../components/layout/TopBar';
import TransformerAnomalyFrame from '../components/TransformerAnomalyFrame';

import { useActiveReplay } from '../context/ActiveReplayContext';
import { useTransformer } from '../context/TransformerContext';
import { api } from '../services/api';

const formatValue = (value, digits = 1) => (
  value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value))
    ? Number(value).toFixed(digits)
    : 'Unavailable'
);

function Metric({ icon: Icon, label, value, detail, tone = 'purple' }) {
  const tones = {
    purple: 'text-violet-300',
    amber: 'text-amber-300',
    red: 'text-red-300',
    green: 'text-emerald-300',
  };

  return (
    <article className="gg-card p-4">
      <div className="flex items-center justify-between">
        <p className="text-xs text-slate-400">{label}</p>
        <Icon className={`h-4 w-4 ${tones[tone]}`} />
      </div>
      <p className="mt-3 text-2xl font-bold text-white">{value}</p>
      {detail && <p className="mt-1 text-[11px] text-slate-500">{detail}</p>}
    </article>
  );
}

export default function Dashboard({ onMenuClick }) {
  const { selectedTransformer, setSelectedTransformer } = useTransformer();
  const replay = useActiveReplay();
  const [overview, setOverview] = useState(null);
  const [assets, setAssets] = useState([]);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (replay?.activeRunId) {
      setLoading(false);
      setError(null);
      return undefined;
    }
    let active = true;
    let pending = false;
    const refresh = async () => {
      if (pending) return;
      pending = true;
      try {
        const [overviewResult, assetResult, summaryResult] = await Promise.allSettled([
          api.getTransformerOverview(),
          api.getTransformerAssets(),
          api.getDashboardSummary(selectedTransformer),
        ]);
        if (!active) return;
        const overviewData = overviewResult.status === 'fulfilled' ? overviewResult.value : null;
        const assetData = assetResult.status === 'fulfilled' ? assetResult.value : null;
        const summaryData = summaryResult.status === 'fulfilled' ? summaryResult.value : null;
        setOverview(overviewData);
        setAssets(assetData?.assets || overviewData?.assets || []);
        setSummary(summaryData);
        if (!overviewData && summaryData) {
          setOverview({
            asset_count: 1,
            active_incident_count: summaryData.active_alerts_count || 0,
            source: 'Dashboard summary',
            assets: [{
              asset_id: summaryData.transformer_id,
              name: summaryData.transformer_name,
              status: summaryData.status,
              health_score: summaryData.health_score,
              risk_score: null,
              thermal_stress_index: summaryData.thermal_stress_index,
              thermal_stress_level: summaryData.thermal_stress_level,
              latest_reading: {
                timestamp: summaryData.last_updated,
                temperature: summaryData.temperature,
                ambient_temperature: null,
                vibration: summaryData.vibration,
                humidity: summaryData.humidity,
                current: summaryData.load_current,
                voltage: summaryData.voltage,
                source: 'Backend dashboard summary',
              },
              active_incidents: [],
            }],
          });
        }
        setError(null);
      } catch (err) {
        if (active) setError(err.message || 'Backend unavailable');
      } finally {
        pending = false;
        if (active) setLoading(false);
      }
    };

    refresh();
    const timer = window.setInterval(refresh, 5000);

    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [replay?.activeRunId, selectedTransformer]);

  const replayAsset = replay?.activeRunId && replay?.derived
    ? {
        asset_id: 'TX-101',
        name: 'Main Substation Transformer',
        location: 'North Substation - Bay 4',
        status: replay.derived.status,
        health_score: replay.derived.healthScore,
        risk_score: replay.derived.riskScore,
        thermal_stress_index: replay.derived.thermalStressIndex,
        thermal_stress_level: replay.derived.thermalStressLevel,
        layer2_score: replay.derived.l2Score,
        layer2_threshold: replay.derived.l2Thresh,
        case_id: replay.activeCaseId,
        replay_status: replay.status,
        latest_reading: {
          timestamp: replay.derived.validPoints[replay.derived.validPoints.length - 1]?.timestamp,
          temperature: replay.derived.oti,
          ambient_temperature: replay.derived.ati,
          current: replay.derived.current,
          voltage: replay.derived.voltage,
          load: replay.derived.current,
          power_factor: 0.95,
          source: `REPLAY · ${replay.activeCaseId}`,
        },
        active_incidents: replay.derived.activeIncidents.map((inc) => ({
          incident_id: inc.unified_incident_id,
          status: inc.status,
          severity: inc.severity,
          updated_at: new Date().toISOString(),
        })),
      }
    : null;

  const asset = replayAsset
    || overview?.assets?.find((item) => item.asset_id === selectedTransformer)
    || overview?.assets?.[0];
  const displayAssets = replayAsset
    ? [replayAsset, ...assets.filter((item) => item.asset_id !== replayAsset.asset_id)]
    : assets;
  const reading = asset?.latest_reading;
  const incidents = asset?.active_incidents || [];
  const counts = {
    critical: incidents.filter((item) => item.severity === 'CRITICAL').length,
    warning: incidents.filter((item) => item.severity === 'WARNING').length,
  };
  const healthTrend = replayAsset
    ? replay.derived?.validPoints?.slice(-40).map((pt) => ({
        time: pt.timestamp ? new Date(pt.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '',
        health: replay.derived.healthScore ?? asset.health_score,
      })) || []
    : (summary?.health_trend || []).map((pt) => ({
        time: pt.date_label || new Date(pt.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        health: Number(pt.health_score),
      }));

  return (
    <TransformerAnomalyFrame>
    <div className="space-y-6">
      <TopBar
        titleWhite="Transformer"
        titleAccent="Dashboard"
        subtitle="Live asset readings and persisted incident status"
        onMenuClick={onMenuClick}
      />

      {error && (
        <section className="gg-card border-l-4 border-red-500 p-5" role="alert">
          <h2 className="font-bold text-red-300">Backend unavailable</h2>
          <p className="mt-1 text-sm text-slate-400">{error}</p>
        </section>
      )}

      {loading ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label="Loading dashboard">
          {[0, 1, 2, 3].map((item) => (
            <div key={item} className="gg-card h-28 animate-pulse" />
          ))}
        </div>
      ) : !asset ? (
        <section className="gg-card p-8 text-center">
          <h2 className="font-semibold text-white">No transformer data available</h2>
          <p className="mt-2 text-sm text-slate-400">
            Create or select an asset and ingest telemetry to populate this dashboard.
          </p>
        </section>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Metric
              icon={Gauge}
              label="Health score"
              value={asset.health_score != null ? `${formatValue(asset.health_score)} / 100` : `${overview?.asset_count ?? 'N/A'} assets`}
              detail={asset.case_id ? `Replay ${asset.case_id} · ${asset.replay_status}` : 'Persisted asset records'}
              tone={asset.health_score != null && asset.health_score < 60 ? 'red' : asset.health_score != null && asset.health_score < 80 ? 'amber' : 'green'}
            />
            <Metric
              icon={Activity}
              label="Thermal stress"
              value={asset.thermal_stress_index != null ? `${formatValue(asset.thermal_stress_index, 2)} · ${asset.thermal_stress_level}` : `${overview?.active_incident_count ?? 0} incidents`}
              detail={asset.layer2_score != null ? `Layer 2 error ${formatValue(asset.layer2_score, 4)} / ${formatValue(asset.layer2_threshold, 4)}` : 'Persisted Layer 3 incidents'}
              tone={asset.thermal_stress_index >= 0.67 ? 'red' : asset.thermal_stress_index >= 0.34 ? 'amber' : 'green'}
            />
            <Metric icon={AlertTriangle} label="Critical incidents" value={counts.critical} detail="Active Layer 3 severity" tone="red" />
            <Metric icon={Clock3} label="Warning incidents" value={counts.warning} detail="Active Layer 3 severity" tone="amber" />
          </div>

          <section className="grid grid-cols-1 gap-4 xl:grid-cols-[1.4fr_1fr]">
            <article className="gg-card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-[0.16em] text-violet-300">Selected asset</p>
                  <h2 className="mt-1 text-xl font-bold text-white">{asset.asset_id} · {asset.name}</h2>
                  <p className="mt-1 text-sm text-slate-400">{asset.location}</p>
                </div>
                <select
                  aria-label="Select transformer"
                  value={asset.asset_id}
                  onChange={(event) => setSelectedTransformer(event.target.value)}
                  className="rounded-lg border border-violet-400/20 bg-black/50 px-3 py-2 text-xs text-white"
                >
                  {displayAssets.map((item) => (
                    <option key={item.asset_id} value={item.asset_id}>{item.asset_id}</option>
                  ))}
                </select>
              </div>
              <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
                <Metric icon={Thermometer} label="Temperature" value={`${formatValue(reading?.temperature)} °C`} detail="Latest reading" />
                <Metric icon={Thermometer} label="Ambient" value={`${formatValue(reading?.ambient_temperature)} °C`} detail="Latest reading" />
                <Metric icon={Zap} label="Current" value={`${formatValue(reading?.current)} A`} detail="Latest reading" />
                <Metric icon={Zap} label="Voltage" value={`${formatValue(reading?.voltage)} V`} detail="Latest reading" />
                <Metric icon={Zap} label="Load" value={formatValue(reading?.load)} detail="As received" />
                <Metric icon={Activity} label="Power factor" value={formatValue(reading?.power_factor, 2)} detail="Latest reading" />
              </div>
              <p className="mt-4 text-xs text-slate-500">
                Source: {reading?.source || 'No data'} · Timestamp:{' '}
                {reading?.timestamp ? new Date(reading.timestamp).toLocaleString() : 'No telemetry'}
              </p>
            </article>

            <article className="gg-card p-5">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-[0.16em] text-violet-300">Incident status</p>
                  <h2 className="mt-1 text-lg font-bold text-white">Persisted incidents</h2>
                </div>
                <span className="rounded-full border border-amber-400/20 bg-amber-400/10 px-2.5 py-1 text-[10px] text-amber-300">
                  No derived score
                </span>
              </div>
              {incidents.length === 0 ? (
                <p className="mt-6 rounded-lg border border-slate-700/70 bg-black/20 p-4 text-sm text-slate-400">
                  No active incidents are recorded for this asset. This does not imply that disconnected detection engines evaluated the latest reading.
                </p>
              ) : (
                <div className="mt-4 space-y-2">
                  {incidents.map((incident) => (
                    <div key={incident.incident_id} className="rounded-lg border border-violet-400/15 bg-black/25 p-3">
                      <div className="flex justify-between gap-2">
                        <span className="truncate text-xs text-slate-300">{incident.incident_id}</span>
                        <span className={`text-xs font-bold ${incident.severity === 'CRITICAL' ? 'text-red-300' : 'text-amber-300'}`}>
                          {incident.severity}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        {incident.status} · {new Date(incident.updated_at).toLocaleString()}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </article>
          </section>

          <section className="gg-card p-5">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-white">Health score trend</p>
                <p className="mt-1 text-[11px] text-slate-500">Backend health history for the selected replay or transformer</p>
              </div>
              <span className="text-[11px] text-slate-500">Live updates</span>
            </div>
            <div className="h-64 w-full">
              {healthTrend.length ? (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={healthTrend} margin={{ top: 8, right: 12, left: -24, bottom: 0 }}>
                    <defs>
                      <linearGradient id="dashboardHealthArea" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#C8A6DC" stopOpacity={0.38} />
                        <stop offset="95%" stopColor="#C8A6DC" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                    <XAxis dataKey="time" stroke="#7B7587" fontSize={10} tickLine={false} minTickGap={28} />
                    <YAxis domain={[0, 100]} stroke="#7B7587" fontSize={10} tickLine={false} axisLine={false} />
                    <Tooltip
                      contentStyle={{ background: '#17131D', border: '1px solid rgba(200,166,220,.25)', borderRadius: 10, fontSize: 12 }}
                      formatter={(value) => [`${Number(value).toFixed(1)}%`, 'Health']}
                    />
                    <Area type="monotone" dataKey="health" stroke="#C8A6DC" strokeWidth={2.5} fill="url(#dashboardHealthArea)" />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-white/[0.08] text-sm text-slate-500">
                  Health trend is unavailable from the backend.
                </div>
              )}
            </div>
          </section>

          <section className="gg-card p-5">
            <div className="flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 className="font-bold text-white">Transformer assets</h2>
                <p className="mt-1 text-xs text-slate-500">Backend asset metadata and latest reading availability</p>
              </div>
              <span className="text-[11px] text-slate-500">Backend source: {overview?.source || (replay?.activeRunId ? 'Replay snapshot' : 'Backend')}</span>
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
              {displayAssets.map((item) => (
                <button
                  key={item.asset_id}
                  onClick={() => setSelectedTransformer(item.asset_id)}
                  className={`rounded-xl border p-4 text-left transition ${
                    selectedTransformer === item.asset_id
                      ? 'border-violet-400/40 bg-violet-500/10'
                      : 'border-slate-700/70 bg-black/20 hover:border-violet-400/25'
                  }`}
                >
                  <div className="flex justify-between gap-3">
                    <span className="font-semibold text-white">{item.asset_id}</span>
                    <span className="text-xs text-slate-400">
                      {overview?.assets?.find((entry) => entry.asset_id === item.asset_id)?.latest_reading
                        ? 'Telemetry present'
                        : 'No telemetry'}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-slate-400">{item.name}</p>
                  <p className="mt-3 text-xs text-slate-500">{item.location} · {item.status}</p>
                  <p className="mt-1 text-xs text-slate-500">
                    Capacity: {item.capacity ?? 'N/A'} · Installed: {item.installation_date ?? 'N/A'}
                  </p>
                </button>
              ))}
            </div>
          </section>
        </>
      )}
    </div>
    </TransformerAnomalyFrame>
  );
}
