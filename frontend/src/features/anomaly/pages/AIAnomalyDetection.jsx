import React, { useEffect, useState } from 'react';
import { AlertTriangle, BrainCircuit, ShieldCheck } from 'lucide-react';
import Header from '../../../components/layout/Header';
import { api } from '../../../services/apiClient';

const FEATURE_ORDER = ['ATI', 'OTI', 'OTI_ATI_DIFF', 'CURRENT_AGG', 'VOLTAGE_AGG'];

function Detail({ label, value }) {
  return (
    <div className="rounded-xl border border-pink-400/10 bg-black/25 p-3">
      <p className="text-[11px] text-slate-500">{label}</p>
      <p className="mt-1 break-all text-sm font-semibold text-slate-200">{value ?? 'N/A'}</p>
    </div>
  );
}

export default function AIAnomalyDetection() {
  const [model, setModel] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    Promise.all([api.getTransformerModelStatus(), api.getTransformerIncidents()])
      .then(([modelStatus, incidentData]) => {
        if (!active) return;
        setModel(modelStatus);
        const sources = (incidentData.recent_incidents || [])
          .flatMap((incident) => incident.source_events || [])
          .filter((source) => source.source_layer === 'LAYER2');
        setIncidents(sources);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Backend unavailable');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  return (
    <div className="space-y-6">
      <Header title="AI Anomaly Detection" subtitle="Frozen Layer 2 model configuration and runtime availability" />

      {error && <div className="gridguard-card border-l-4 border-red-500 p-4 text-sm text-red-300">Backend unavailable: {error}</div>}
      {loading && <div className="gridguard-card h-40 animate-pulse" />}

      {!loading && model && (
        <>
          <section className="gridguard-card border-l-4 border-amber-400 p-5">
            <div className="flex items-start gap-3">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
              <div>
                <h2 className="font-bold text-white">Inference runtime is not connected</h2>
                <p className="mt-1 text-sm text-slate-400">Artifacts and threshold configuration are reported from the frozen package. No current reconstruction score or model decision is available from the active API.</p>
              </div>
            </div>
          </section>

          <section className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <article className="gridguard-card p-5 lg:col-span-2">
              <div className="flex items-center gap-2">
                <BrainCircuit className="h-5 w-5 text-pink-300" />
                <h2 className="font-bold text-white">Frozen runtime contract</h2>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
                <Detail label="Runtime" value={model.runtime_status} />
                <Detail label="Artifact integrity" value={model.hashes_match ? 'VERIFIED' : 'MISMATCH'} />
                <Detail label="Configuration" value={model.configuration_matches ? 'VERIFIED' : 'MISMATCH'} />
                <Detail label="Window / warm-up" value={`${model.window} readings`} />
                <Detail label="Entry threshold" value={model.threshold} />
                <Detail label="Recovery boundary" value={model.recovery_threshold} />
                <Detail label="Threshold version" value={model.threshold_version} />
                <Detail label="Event policy" value={`${model.n_enter} enter · ${model.exit_ratio} exit ratio · ${model.n_exit} exit`} />
                <Detail label="Model event output" value={model.event_status} />
              </div>
              <div className="mt-4">
                <p className="text-[11px] text-slate-500">Exact feature order</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {(model.features || FEATURE_ORDER).map((feature, index) => (
                    <span key={feature} className="rounded-lg border border-pink-400/20 bg-pink-500/5 px-3 py-1.5 text-xs text-pink-100">{index + 1}. {feature}</span>
                  ))}
                </div>
              </div>
            </article>

            <article className="gridguard-card p-5">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-5 w-5 text-emerald-300" />
                <h2 className="font-bold text-white">Artifact fingerprints</h2>
              </div>
              <div className="mt-4 space-y-3">
                <Detail label="Checkpoint SHA-256" value={model.model_sha256} />
                <Detail label="Scaler SHA-256" value={model.scaler_sha256} />
              </div>
            </article>
          </section>

          <section className="gridguard-card p-5">
            <h2 className="font-bold text-white">Persisted Layer 2 source events</h2>
            {incidents.length === 0 ? (
              <p className="mt-3 text-sm text-slate-400">No Layer 2 events are persisted in the connected incident database.</p>
            ) : (
              <ul className="mt-3 space-y-2">
                {incidents.map((source, index) => (
                  <li key={`${source.source_event_id || 'event'}-${index}`} className="flex flex-wrap justify-between gap-2 rounded-lg border border-pink-400/10 bg-black/20 p-3 text-xs">
                    <span className="text-slate-300">{source.source_event_id || 'Unknown source event'} · {source.source_status}</span>
                    <span className="text-slate-500">{source.source_timestamp || 'Timestamp unavailable'}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
