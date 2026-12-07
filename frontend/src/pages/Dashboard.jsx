import React, { useEffect, useState } from 'react';
import { Activity, AlertTriangle, Clock3, Gauge, Thermometer, Zap } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import { useTransformer } from '../context/TransformerContext';
import { api } from '../services/api';

const formatValue = (value, digits = 1) => (
  value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value))
    ? Number(value).toFixed(digits)
    : 'N/A'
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
  const [overview, setOverview] = useState(null);
  const [assets, setAssets] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    let pending = false;
    const refresh = async () => {
      if (pending) return;
      pending = true;
      try {
        const [overviewData, assetData] = await Promise.all([
          api.getTransformerOverview(),
          api.getTransformerAssets(),
        ]);
        if (!active) return;
        setOverview(overviewData);
        setAssets(assetData.assets || []);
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
  }, []);

  const asset = overview?.assets?.find((item) => item.asset_id === selectedTransformer)
    || overview?.assets?.[0];
  const reading = asset?.latest_reading;
  const incidents = asset?.active_incidents || [];
  const counts = {
    critical: incidents.filter((item) => item.severity === 'CRITICAL').length,
    warning: incidents.filter((item) => item.severity === 'WARNING').length,
  };

  return (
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
            <Metric icon={Gauge} label="Transformer assets" value={overview.asset_count} detail="Persisted asset records" />
            <Metric
              icon={Activity}
              label="Active incidents"
              value={overview.active_incident_count}
              detail="Persisted Layer 3 incidents"
              tone={overview.active_incident_count ? 'amber' : 'green'}
            />
            <Metric icon={AlertTriangle} label="Critical incidents" value={counts.critical} detail="Current incident severity" tone="red" />
            <Metric icon={Clock3} label="Warning incidents" value={counts.warning} detail="Current incident severity" tone="amber" />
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
                  {assets.map((item) => (
                    <option key={item.asset_id} value={item.asset_id}>{item.asset_id}</option>
                  ))}
                </select>
              </div>
              <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
                <Metric icon={Thermometer} label="Temperature" value={`${formatValue(reading?.temperature)} °C`} detail="Latest reading" />
                <Metric icon={Thermometer} label="Ambient" value={`${formatValue(reading?.ambient_temperature)} °C`} detail="Latest reading" />
                <Metric icon={Activity} label="Humidity" value={`${formatValue(reading?.humidity)} %`} detail="Latest reading" />
                <Metric icon={Activity} label="Vibration" value={`${formatValue(reading?.vibration, 2)} mm/s`} detail="Latest reading" />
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
            <div className="flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 className="font-bold text-white">Transformer assets</h2>
                <p className="mt-1 text-xs text-slate-500">Backend asset metadata and latest reading availability</p>
              </div>
              <span className="text-[11px] text-slate-500">Backend source: {overview.source}</span>
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
              {assets.map((item) => (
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
                      {overview.assets.find((entry) => entry.asset_id === item.asset_id)?.latest_reading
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
  );
}
