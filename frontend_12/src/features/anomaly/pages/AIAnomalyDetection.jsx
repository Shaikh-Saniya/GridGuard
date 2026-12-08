import React, { useEffect, useState } from 'react';
import { AlertTriangle, BrainCircuit, Radio } from 'lucide-react';
import Header from '../../../components/layout/Header';
import Layer2HistoryChart from '../../../components/Layer2HistoryChart';
import { useTransformer } from '../../../contexts/TransformerContext';
import { api } from '../../../services/apiClient';

const FEATURE_ORDER = ['ATI', 'OTI', 'OTI_ATI_DIFF', 'CURRENT_AGG', 'VOLTAGE_AGG'];

function Detail({ label, value }) {
  return (
    <div className="rounded-xl border border-pink-400/10 bg-black/25 p-3">
      <p className="text-[11px] text-slate-500">{label}</p>
      <p className="mt-1 break-all text-sm font-semibold text-slate-200">{value ?? 'Unavailable'}</p>
    </div>
  );
}

export default function AIAnomalyDetection() {
  const { selectedTransformer } = useTransformer();
  const [model, setModel] = useState(null);
  const [events, setEvents] = useState([]);
  const [anomalyData, setAnomalyData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [modelStatus, history, anomalyStatus] = await Promise.all([
          api.getTransformerModelStatus(),
          api.getTransformerLayer2History(selectedTransformer, 96),
          api.getAnomalyStatus(selectedTransformer).catch(() => null),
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
  }, [selectedTransformer]);

  const latest = events.length ? events[events.length - 1] : null;
  const latestPayload = latest?.payload || {};
  const fallbackResult = anomalyData?.current_result;
  const threshold = latestPayload.threshold ?? (events.length ? model?.threshold : fallbackResult?.threshold ?? model?.threshold);
  const score = latestPayload.overall_score ?? fallbackResult?.reconstruction_error;
  const numericScore = score == null ? null : Number(score);
  const eventState = latestPayload.detail?.event_state || latest?.source_status || fallbackResult?.status || 'NO_DATA';
  const chartEvents = events.length > 0
    ? events
    : (anomalyData?.reconstruction_history || []).map((pt) => ({
        timestamp: null,
        source_event_id: pt.timestamp || pt.x,
        source_status: pt.is_anomaly ? 'ANOMALY' : 'NORMAL',
        payload: { overall_score: pt.value, detail: { event_state: pt.is_anomaly ? 'ANOMALY' : 'NORMAL' } },
      }));

  return (
    <div className="space-y-6">
      <Header title="AI Anomaly Detection" subtitle={`Frozen Layer 2 model status and persisted inference history · ${selectedTransformer}`} />

      {error && (
        <div role="alert" className="gridguard-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          Layer 2 backend data unavailable: {error}
        </div>
      )}

      <section className="grid gap-4 lg:grid-cols-3">
        <article className="gridguard-card p-5 lg:col-span-2">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <BrainCircuit className="h-5 w-5 text-pink-300" />
                <h2 className="font-bold text-white">Frozen Layer 2 runtime</h2>
              </div>
              <p className="mt-1 text-xs text-slate-500">Backend model contract and persisted source events; not sample predictions.</p>
            </div>
            <span className="rounded-full border border-pink-400/30 px-3 py-1 text-xs text-pink-200">
              {model?.runtime_status || (loading ? 'CHECKING' : 'UNAVAILABLE')}
            </span>
          </div>
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Detail label="Latest reconstruction score" value={numericScore == null || !Number.isFinite(numericScore) ? 'No inference' : numericScore.toFixed(6)} />
            <Detail label="Entry threshold" value={threshold} />
            <Detail label="Latest event state" value={eventState} />
            <Detail label="Window" value={model?.window ? `${model.window} readings` : null} />
            <Detail label="Threshold version" value={model?.threshold_version} />
            <Detail label="Event policy" value={model ? `${model.n_enter} enter · ${model.exit_ratio} exit ratio · ${model.n_exit} exit` : null} />
            <Detail label="Artifact integrity" value={model ? (model.hashes_match ? 'VERIFIED' : 'MISMATCH') : null} />
            <Detail label="Configuration" value={model ? (model.configuration_matches ? 'VERIFIED' : 'MISMATCH') : null} />
            <Detail label="Persisted snapshots" value={events.length} />
          </div>
          <div className="mt-4">
            <p className="text-[11px] text-slate-500">Exact feature order</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {(model?.features || FEATURE_ORDER).map((feature, index) => (
                <span key={feature} className="rounded-lg border border-pink-400/20 bg-pink-500/5 px-3 py-1.5 text-xs text-pink-100">
                  {index + 1}. {feature}
                </span>
              ))}
            </div>
          </div>
        </article>

        <article className="gridguard-card p-5">
          <div className="flex items-center gap-2">
            <Radio className="h-5 w-5 text-pink-300" />
            <h2 className="font-bold text-white">Latest persisted event</h2>
          </div>
          {latest ? (
            <div className="mt-4 space-y-3 text-sm">
              <p className="font-semibold text-pink-200">{latest.source_status} · {eventState}</p>
              <p className="break-all text-xs text-slate-400">{latest.source_event_id || 'No confirmed event identity'}</p>
              <p className="text-xs text-slate-500">{latest.timestamp || 'Timestamp unavailable'}</p>
              <p className="text-xs text-slate-400">{latest.device_id}</p>
            </div>
          ) : (
            <p className="mt-4 text-sm text-slate-500">
              {loading ? 'Loading persisted events…' : 'No Layer 2 inference snapshots have been persisted yet.'}
            </p>
          )}
          {model?.runtime_errors?.length > 0 && (
            <div className="mt-4 flex gap-2 rounded-lg border border-amber-500/20 bg-amber-500/5 p-3 text-xs text-amber-200">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{model.runtime_errors.join('; ')}</span>
            </div>
          )}
        </article>
      </section>

      <section className="gridguard-card p-5">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="font-bold text-white">Actual reconstruction scores</h2>
            <p className="mt-1 text-xs text-slate-500">Persisted backend inference history; no synthetic points or feature-share estimates.</p>
          </div>
          <span className="text-xs text-slate-500">Auto-refreshes every 5 seconds</span>
        </div>
        <Layer2HistoryChart events={chartEvents} threshold={threshold} />
      </section>

      <section className="gridguard-card p-5">
        <h2 className="font-bold text-white">Persisted Layer 2 source events</h2>
        {events.length === 0 ? (
          <p className="mt-3 text-sm text-slate-400">No Layer 2 inference snapshots have been persisted for this Transformer.</p>
        ) : (
          <ul className="mt-3 max-h-72 space-y-2 overflow-auto">
            {[...events].reverse().map((event, index) => (
              <li key={`${event.timestamp}-${event.source_event_id || index}`} className="flex flex-wrap justify-between gap-2 rounded-lg border border-pink-400/10 bg-black/20 p-3 text-xs">
                <span className="text-slate-300">
                  {event.source_status} · {event.payload?.detail?.event_state || 'state unavailable'} · score {event.payload?.overall_score ?? 'N/A'}
                </span>
                <span className="text-slate-500">{event.timestamp || 'Timestamp unavailable'}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
