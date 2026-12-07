import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, Clock3, Gauge, Thermometer, Zap } from 'lucide-react';
import Header from '../../../components/layout/Header';
import { useTransformer } from '../../../contexts/TransformerContext';
import { api } from '../../../services/apiClient';

const number = (value, digits = 1) => (
  Number.isFinite(value) ? Number(value).toFixed(digits) : 'N/A'
);

function Metric({ icon: Icon, label, value, detail, tone = 'pink' }) {
  const tones = {
    pink: 'text-pink-300 border-pink-400/15',
    amber: 'text-amber-300 border-amber-400/15',
    red: 'text-red-300 border-red-400/20',
    green: 'text-emerald-300 border-emerald-400/15',
  };
  return (
    <article className={`gridguard-card border p-4 ${tones[tone]}`}>
      <div className="flex items-center justify-between">
        <p className="text-xs text-slate-400">{label}</p>
        <Icon className="h-4 w-4" />
      </div>
      <p className="mt-3 text-2xl font-bold text-white">{value}</p>
      {detail && <p className="mt-1 text-[11px] text-slate-500">{detail}</p>}
    </article>
  );
}

export default function Dashboard() {
  const { selectedTransformer, setSelectedTransformer } = useTransformer();
  const [overview, setOverview] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    api.getTransformerOverview().then((overviewData) => {
      if (!active) return;
      setOverview(overviewData);
      setError(null);
    }).catch((err) => {
      if (active) setError(err.message || 'Backend unavailable');
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, []);

  const assets = overview?.assets || [];
  const asset = assets.find((item) => item.asset_id === selectedTransformer)
    || assets[0];
  const reading = asset?.latest_reading;
  const incidents = asset?.active_incidents || [];
  const counts = {
    critical: incidents.filter((item) => item.severity === 'CRITICAL').length,
    warning: incidents.filter((item) => item.severity === 'WARNING').length,
  };

  return (
    <div className="space-y-6">
      <Header
        title="Transformer Dashboard"
        subtitle="Live asset readings and persisted incident status"
        showTransformerSelector={false}
      />

      {error && (
        <section className="gridguard-card border-l-4 border-red-500 p-5">
          <h2 className="font-bold text-red-300">Backend unavailable</h2>
          <p className="mt-1 text-sm text-slate-400">{error}</p>
        </section>
      )}

      {loading ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[0, 1, 2, 3].map((item) => <div key={item} className="gridguard-card h-28 animate-pulse" />)}
        </div>
      ) : !asset ? (
        <section className="gridguard-card p-8 text-center">
          <h2 className="font-semibold text-white">No transformer data available</h2>
          <p className="mt-2 text-sm text-slate-400">Create or select an asset and ingest telemetry to populate this dashboard.</p>
        </section>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Metric icon={Gauge} label="Transformer assets" value={overview.asset_count} detail="Persisted asset records" />
            <Metric icon={Activity} label="Active incidents" value={overview.active_incident_count} detail="Persisted Layer 3 incidents" tone={overview.active_incident_count ? 'amber' : 'green'} />
            <Metric icon={AlertTriangle} label="Critical incidents" value={counts.critical} detail="Current incident severity" tone="red" />
            <Metric icon={Clock3} label="Warning incidents" value={counts.warning} detail="Current incident severity" tone="amber" />
          </div>

          <section className="grid grid-cols-1 gap-4 xl:grid-cols-[1.4fr_1fr]">
            <article className="gridguard-card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-[0.16em] text-pink-300">Selected asset</p>
                  <h2 className="mt-1 text-xl font-bold text-white">{asset.asset_id} · {asset.name}</h2>
                  <p className="mt-1 text-sm text-slate-400">{asset.location}</p>
                </div>
                <select
                  aria-label="Select transformer"
                  value={selectedTransformer}
                  onChange={(event) => setSelectedTransformer(event.target.value)}
                  className="rounded-lg border border-pink-400/20 bg-black/50 px-3 py-2 text-xs text-white"
                >
                  {assets.map((item) => <option key={item.asset_id} value={item.asset_id}>{item.asset_id}</option>)}
                </select>
              </div>
              <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
                <Metric icon={Thermometer} label="Temperature" value={`${number(reading?.temperature)} °C`} detail="Latest persisted reading" />
                <Metric icon={Thermometer} label="Ambient" value={`${number(reading?.ambient_temperature)} °C`} detail="Latest persisted reading" />
                <Metric icon={Activity} label="Vibration" value={`${number(reading?.vibration, 2)} mm/s`} detail="Latest persisted reading" />
                <Metric icon={Zap} label="Current" value={`${number(reading?.current)} A`} detail="Latest persisted reading" />
                <Metric icon={Activity} label="Humidity" value={`${number(reading?.humidity)} %`} detail="Latest persisted reading" />
                <Metric icon={Zap} label="Voltage" value={`${number(reading?.voltage)} V`} detail="Latest persisted reading" />
                <Metric icon={Gauge} label="Load" value={number(reading?.load)} detail="Latest persisted reading" />
                <Metric icon={Gauge} label="Power factor" value={number(reading?.power_factor, 2)} detail="Latest persisted reading" />
              </div>
              <p className="mt-4 text-xs text-slate-500">
                Source: {reading?.source || 'No data'} · Timestamp: {reading?.timestamp ? new Date(reading.timestamp).toLocaleString() : 'No telemetry'}
              </p>
            </article>

            <article className="gridguard-card p-5">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-xs uppercase tracking-[0.16em] text-pink-300">Incident status</p>
                  <h2 className="mt-1 text-lg font-bold text-white">Actual persisted incidents</h2>
                </div>
                <span className="rounded-full border border-amber-400/20 bg-amber-400/10 px-2.5 py-1 text-[10px] text-amber-300">No derived score</span>
              </div>
              {incidents.length === 0 ? (
                <p className="mt-6 rounded-lg border border-slate-700/70 bg-black/20 p-4 text-sm text-slate-400">No active incidents are recorded for this asset. This does not imply the disconnected detection engines evaluated the latest reading.</p>
              ) : (
                <div className="mt-4 space-y-2">
                  {incidents.map((incident) => (
                    <div key={incident.incident_id} className="rounded-lg border border-pink-400/15 bg-black/25 p-3">
                      <div className="flex justify-between gap-2">
                        <span className="truncate text-xs text-slate-300">{incident.incident_id}</span>
                        <span className={`text-xs font-bold ${incident.severity === 'CRITICAL' ? 'text-red-300' : 'text-amber-300'}`}>{incident.severity}</span>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">{incident.status} · {new Date(incident.updated_at).toLocaleString()}</p>
                    </div>
                  ))}
                </div>
              )}
            </article>
          </section>

          <section className="gridguard-card p-5">
            <div className="flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 className="font-bold text-white">Transformer assets</h2>
                <p className="mt-1 text-xs text-slate-500">Asset metadata and latest persisted reading availability</p>
              </div>
              <span className="text-[11px] text-slate-500">Backend source: {overview.source}</span>
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
              {assets.map((item) => (
                <button
                  key={item.asset_id}
                  onClick={() => setSelectedTransformer(item.asset_id)}
                  className={`rounded-xl border p-4 text-left transition ${selectedTransformer === item.asset_id ? 'border-pink-400/40 bg-pink-500/10' : 'border-slate-700/70 bg-black/20 hover:border-pink-400/25'}`}
                >
                  <div className="flex justify-between gap-3">
                    <span className="font-semibold text-white">{item.asset_id}</span>
                    <span className="text-xs text-slate-400">{item.latest_reading ? 'Telemetry present' : 'No telemetry'}</span>
                  </div>
                  <p className="mt-1 text-sm text-slate-400">{item.name}</p>
                  <p className="mt-3 text-xs text-slate-500">{item.location} · {item.status}</p>
                </button>
              ))}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
