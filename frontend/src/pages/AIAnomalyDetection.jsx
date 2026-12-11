import React, { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, BrainCircuit, Radio } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import TransformerAnomalyFrame from '../components/TransformerAnomalyFrame';

import Layer2HistoryChart from '../components/Layer2HistoryChart';
import { useActiveReplay } from '../context/ActiveReplayContext';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';

export default function AIAnomalyDetection({ onMenuClick }) {
  const { assets, selectedAsset, selectedAssetId, setSelectedAssetId, sampleMode } = useSampleData();
  const replay = useActiveReplay();
  const [model, setModel] = useState(null);
  const [events, setEvents] = useState([]);
  const [anomalyData, setAnomalyData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (sampleMode || selectedAsset.type !== 'Transformer') {
      setLoading(false);
      setModel(null);
      setEvents([]);
      setAnomalyData(null);
      setError('');
      return undefined;
    }
    if (replay?.activeRunId) {
      setLoading(false);
      setError('');
      if (replay.derived) {
        setEvents(
          replay.derived.scoredPoints.slice(-96).map((pt) => ({
            timestamp: pt.timestamp,
            source_event_id: `${replay.activeRunId}:${pt.seq}`,
            source_status: pt.l2Score > pt.l2Thresh ? 'ACTIVE' : 'NORMAL',
            payload: pt.layer2,
          })),
        );
      }
      return undefined;
    }

    let active = true;
    const load = async () => {
      try {
        const [modelStatus, history, anomalyStatus] = await Promise.all([
          api.getTransformerModelStatus(),
          api.getTransformerLayer2History(selectedAssetId, 96),
          api.getAnomalyStatus(selectedAssetId).catch(() => null),
        ]);
        if (!active) return;
        setModel(modelStatus);
        setEvents(history.events || []);
        setAnomalyData(anomalyStatus);
        setError('');
      } catch (err) {
        if (active) setError(err.message || 'Layer 2 data is unavailable from the backend.');
      } finally {
        if (active) setLoading(false);
      }
    };

    setLoading(true);
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [replay?.activeRunId, replay?.derived, sampleMode, selectedAsset.type, selectedAssetId]);

  const latest = events.length ? events[events.length - 1] : null;
  const latestPayload = latest?.payload || {};
  const fallbackResult = anomalyData?.current_result;
  const threshold = latestPayload.threshold ?? (events.length ? model?.threshold : fallbackResult?.threshold ?? model?.threshold);
  const score = latestPayload.overall_score ?? fallbackResult?.reconstruction_error;
  const scoreNumber = score == null ? null : Number(score);
  const eventState = latestPayload.detail?.event_state || latest?.source_status || fallbackResult?.status || 'NO_DATA';
  const chartEvents = events.length > 0
    ? events
    : (anomalyData?.reconstruction_history || []).map((pt) => ({
        timestamp: null,
        source_event_id: pt.timestamp || pt.x,
        source_status: pt.is_anomaly ? 'ANOMALY' : 'NORMAL',
        payload: { overall_score: pt.value, detail: { event_state: pt.is_anomaly ? 'ANOMALY' : 'NORMAL' } },
      }));
  const eventTone = ['ACTIVE', 'RECOVERING', 'CONFIRMED'].includes(latest?.source_status)
    ? 'text-red-300'
    : latest?.source_status === 'NORMAL'
      ? 'text-emerald-300'
      : 'text-amber-300';
  const featureOrder = useMemo(() => model?.features || [], [model?.features]);
  const runtimeStatus = replay?.activeRunId
    ? (String(replay.derived?.l2Status || 'REPLAY').toUpperCase())
    : (model?.runtime_status || (loading ? 'CHECKING' : 'UNAVAILABLE'));

  return (
    <TransformerAnomalyFrame>
    <div className="space-y-5">
      <TopBar
        titleWhite="AI Anomaly"
        titleAccent="Detection"
        subtitle={`Frozen Layer 2 model status and persisted inference history · ${selectedAssetId}`}
        onMenuClick={onMenuClick}
        rightContent={
          <div className="flex items-center gap-2">
            {assets.slice(0, 3).map((asset) => (
              <button
                key={asset.id}
                onClick={() => setSelectedAssetId(asset.id)}
                className={`px-4 py-1.5 rounded-full text-[12px] font-medium transition-all cursor-pointer ${
                  selectedAssetId === asset.id ? 'gg-pill-active-soft text-white' : 'gg-pill-outline text-[#A6A0B2]'
                }`}
              >
                {asset.id}
              </button>
            ))}
          </div>
        }
      />

      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-200">
          Layer 2 backend data unavailable: {error}
        </div>
      )}

      {(sampleMode || selectedAsset.type !== 'Transformer') ? (
        <section className="gg-card border-l-4 border-amber-400 p-5">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
            <div>
              <h2 className="font-semibold text-white">
                {sampleMode ? 'Sample mode is active' : 'Layer 2 is not configured for this asset type'}
              </h2>
              <p className="mt-1 text-sm text-slate-400">
                {sampleMode
                  ? 'Sample values are not shown as model inference. Switch to backend mode to see persisted Transformer Layer 2 results.'
                  : 'The configured frozen Layer 2 pipeline evaluates Transformer telemetry. No Motor anomaly result is available from this API.'}
              </p>
            </div>
          </div>
        </section>
      ) : (
        <>
          <section className="grid gap-4 lg:grid-cols-[1fr_1.6fr]">
            <article className="gg-card-glow-plum p-5">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-[12px] text-[#AAA3B5]">Anomaly score</p>
                  <p className="mt-3 text-5xl font-semibold text-white tabular-nums">
                    {scoreNumber == null ? 'N/A' : scoreNumber.toFixed(2)}
                  </p>
                  <p className="mt-1 text-sm text-[#D5A5CB]">
                    {scoreNumber != null && threshold != null && scoreNumber > Number(threshold) ? 'High anomaly' : 'Normal behavior'}
                  </p>
                </div>
                <span className={`rounded-full px-3 py-1 text-[10px] ${
                  scoreNumber != null && threshold != null && scoreNumber > Number(threshold)
                    ? 'gg-badge-critical'
                    : 'gg-badge-normal'
                }`}>
                  {scoreNumber != null && threshold != null && scoreNumber > Number(threshold) ? 'ANOMALY' : 'NORMAL'}
                </span>
              </div>
              <div className="mt-5 h-1.5 overflow-hidden rounded-full bg-white/[0.07]">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-violet-300 via-amber-300 to-rose-400"
                  style={{ width: `${scoreNumber == null ? 0 : Math.min(100, (scoreNumber / Math.max(Number(threshold) || 1, scoreNumber)) * 100)}%` }}
                />
              </div>
              <p className="mt-2 text-[11px] text-[#8E8999]">
                Threshold {threshold ?? 'Unavailable'}
              </p>
            </article>

            <article className="gg-card p-5">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-[12px] text-[#AAA3B5]">Input features</p>
                  <p className="mt-1 text-sm font-medium text-white">Frozen model contract</p>
                </div>
                <span className="text-[11px] text-violet-200">{runtimeStatus}</span>
              </div>
              {featureOrder.length > 0 ? (
                <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-5">
                  {featureOrder.map((feature) => (
                    <div key={feature} className="rounded-xl border border-white/[0.08] bg-black/20 p-3">
                      <p className="text-[9px] uppercase tracking-wider text-[#918A9E]">{feature.replaceAll('_', ' ')}</p>
                      <p className="mt-2 text-sm font-semibold text-white">
                        {latestPayload.feature_errors?.[feature] != null
                          ? Number(latestPayload.feature_errors[feature]).toFixed(4)
                          : 'N/A'}
                      </p>
                      <p className="mt-1 text-[9px] text-[#716B7C]">feature error</p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="mt-4 text-sm text-slate-500">Feature contract unavailable.</p>
              )}
            </article>
          </section>

          <section className="grid gap-4 lg:grid-cols-3">
            <article className="gg-card p-5 lg:col-span-2">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <BrainCircuit className="h-5 w-5 text-violet-300" />
                    <h2 className="font-semibold text-white">Frozen Layer 2 runtime</h2>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">Values below come from the backend model contract and persisted source events.</p>
                </div>
                <span className="rounded-full border border-violet-400/30 px-3 py-1 text-xs text-violet-200">
                  {runtimeStatus}
                </span>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
                {[
                  ['Latest reconstruction score', scoreNumber == null || !Number.isFinite(scoreNumber) ? 'No inference' : scoreNumber.toFixed(6)],
                  ['Entry threshold', threshold ?? 'Unavailable'],
                  ['Latest event state', eventState],
                  ['Window', model?.window ? `${model.window} readings` : 'Unavailable'],
                  ['Threshold version', model?.threshold_version || 'Unavailable'],
                  ['Event policy', model ? `${model.n_enter} enter · ${model.exit_ratio} exit ratio · ${model.n_exit} exit` : 'Unavailable'],
                  ['Artifact integrity', model ? (model.hashes_match ? 'VERIFIED' : 'MISMATCH') : 'Unavailable'],
                  ['Configuration', model ? (model.configuration_matches ? 'VERIFIED' : 'MISMATCH') : 'Unavailable'],
                  ['Persisted snapshots', events.length],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-xl border border-white/10 bg-black/20 p-3">
                    <p className="text-[11px] text-slate-500">{label}</p>
                    <p className="mt-1 break-all text-sm font-semibold text-slate-200">{value}</p>
                  </div>
                ))}
              </div>
              {featureOrder.length > 0 && (
                <div className="mt-4">
                  <p className="text-[11px] text-slate-500">Configured feature order</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {featureOrder.map((feature, index) => (
                      <span key={feature} className="rounded-lg border border-violet-400/20 bg-violet-500/5 px-3 py-1.5 text-xs text-violet-100">
                        {index + 1}. {feature}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </article>

            <article className="gg-card p-5">
              <div className="flex items-center gap-2">
                <Radio className="h-5 w-5 text-violet-300" />
                <h2 className="font-semibold text-white">Latest persisted event</h2>
              </div>
              {latest ? (
                <div className="mt-4 space-y-3 text-sm">
                  <p className={`font-semibold ${eventTone}`}>{latest.source_status} · {eventState}</p>
                  <p className="break-all text-xs text-slate-400">{latest.source_event_id || 'No confirmed event identity'}</p>
                  <p className="text-xs text-slate-500">{latest.timestamp || 'Timestamp unavailable'}</p>
                  <p className="text-xs text-slate-400">{latest.device_id}</p>
                </div>
              ) : (
                <p className="mt-4 text-sm text-slate-500">
                  {loading ? 'Loading persisted events…' : 'No Layer 2 inference snapshots have been persisted yet.'}
                </p>
              )}
            </article>
          </section>

          <section className="gg-card p-5">
            <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
              <div>
                <h2 className="font-semibold text-white">Actual reconstruction scores</h2>
                <p className="mt-1 text-xs text-slate-500">Persisted backend inference history; no synthetic points or feature-share estimates.</p>
              </div>
              <span className="text-xs text-slate-500">Auto-refreshes every 5 seconds</span>
            </div>
            <Layer2HistoryChart events={chartEvents} threshold={threshold} />
          </section>

          <section className="gg-card p-5">
            <h2 className="font-semibold text-white">Persisted Layer 2 source events</h2>
            {events.length === 0 ? (
              <p className="mt-3 text-sm text-slate-500">No persisted Layer 2 events are available for this Transformer.</p>
            ) : (
              <ul className="mt-3 max-h-72 space-y-2 overflow-auto">
                {[...events].reverse().map((event, index) => (
                  <li key={`${event.timestamp}-${event.source_event_id || index}`} className="flex flex-wrap justify-between gap-2 rounded-lg border border-white/10 bg-black/20 p-3 text-xs">
                    <span className="text-slate-300">
                      {event.source_status} · {event.payload?.detail?.event_state || 'state unavailable'} · score {event.payload?.overall_score ?? 'N/A'}
                    </span>
                    <span className="text-slate-500">{event.timestamp || 'Timestamp unavailable'}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
    </TransformerAnomalyFrame>
  );
}
