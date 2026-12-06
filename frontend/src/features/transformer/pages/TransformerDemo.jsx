import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { api } from '../../../services/apiClient';

const severityStyle = {
  NORMAL: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  WARNING: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  CRITICAL: 'border-red-500/40 bg-red-500/10 text-red-300',
  NOT_EVALUATED: 'border-slate-600 bg-slate-800/60 text-slate-400',
  NOT_CONNECTED: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
};

export default function TransformerDemo() {
  const [cases, setCases] = useState([]);
  const [health, setHealth] = useState(null);
  const [rules, setRules] = useState([]);
  const [model, setModel] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadSnapshot = async () => {
    try {
      const [healthData, ruleData, modelData, incidentData] = await Promise.all([
        api.getTransformerHealth(),
        api.getTransformerRules(),
        api.getTransformerModelStatus(),
        api.getTransformerIncidents(),
      ]);
      setHealth(healthData);
      setRules(ruleData.rule_results || []);
      setModel(modelData);
      setIncidents(incidentData.active_incidents || []);
      setError(null);
    } catch (err) {
      setError(err.message || 'Backend unavailable');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    api.getTransformerDemoCases()
      .then((data) => setCases(data.cases || []))
      .catch((err) => setError(err.message || 'Backend unavailable'));
    loadSnapshot();
  }, []);

  const status = health?.transformer_status || 'NOT_CONNECTED';

  return (
    <div className="space-y-6">
      <Header title="Three-Layer Analysis" subtitle="Actual backend status and persisted source events" />

      {error && (
        <div className="gridguard-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          Backend unavailable: {error}
        </div>
      )}

      <section className="gridguard-card border border-amber-500/25 p-4">
        <h3 className="font-semibold text-amber-300">Live Transformer replay is not connected</h3>
        <p className="mt-1 text-sm text-slate-300">
          The current backend exposes telemetry, model artifacts and persisted incidents, but does not yet feed CSV replay readings through the active Layer 1, Layer 2 and Layer 3 runtimes. Replay controls are intentionally withheld instead of presenting a fake run.
        </p>
      </section>

      <section className={`gridguard-card border-l-4 p-5 ${severityStyle[status] || severityStyle.NOT_CONNECTED}`}>
        <p className="text-xs uppercase tracking-widest text-slate-400">Current incident severity</p>
        <div className="mt-1 flex items-end justify-between gap-4">
          <h2 className="text-3xl font-black">{status}</h2>
          <div className="text-right text-xs text-slate-400">{health?.detection_pipeline_status || 'Checking pipeline'}</div>
        </div>
      </section>

      <section>
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold uppercase tracking-wider text-slate-300">Configured Layer 1 rules</h3>
            <p className="mt-1 text-xs text-slate-500">Inventory from the active Layer 1 configuration; evaluation is not connected to this backend.</p>
          </div>
          <span className="text-xs text-amber-300">{loading ? 'Loading' : 'NOT_CONNECTED'}</span>
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {rules.map((rule) => (
            <article key={rule.rule_id} className={`gridguard-card border p-4 ${severityStyle[rule.status] || severityStyle.NOT_EVALUATED}`}>
              <div className="flex items-start justify-between">
                <div><p className="text-xs text-slate-400">{rule.rule_id}</p><h4 className="mt-1 text-sm font-bold text-white">{rule.rule_name}</h4></div>
                <span className="text-xs font-bold">{rule.status}</span>
              </div>
              <p className="mt-3 text-xs text-slate-400">
                {rule.physical_predicate?.parameter}: activate {rule.physical_predicate?.activation_threshold} {rule.physical_predicate?.unit}; recover {rule.physical_predicate?.recovery_threshold} {rule.physical_predicate?.unit}
              </p>
              <p className="mt-2 text-xs text-slate-500">Last source event: {rule.source_event_id || 'No persisted event'}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="gridguard-card p-5">
          <h3 className="text-sm font-bold text-white">Layer 2 AI</h3>
          {model ? (
            <div className="mt-4 grid grid-cols-2 gap-4 text-sm">
              <div><p className="text-xs text-slate-500">Reconstruction error</p><p className="mt-1 text-lg font-bold text-cyan-300">{health?.layer_2?.reconstruction_error ?? '--'}</p></div>
              <div><p className="text-xs text-slate-500">Threshold</p><p className="mt-1 text-lg font-bold text-cyan-300">{model.threshold}</p></div>
              <div><p className="text-xs text-slate-500">Event status</p><p className="mt-1 font-bold text-white">{model.event_status}</p></div>
              <div><p className="text-xs text-slate-500">Threshold version</p><p className="mt-1 font-bold text-white">{model.threshold_version}</p></div>
              <div><p className="text-xs text-slate-500">Artifact integrity</p><p className="mt-1 font-bold text-white">{model.hashes_match && model.configuration_matches ? 'VERIFIED' : 'MISMATCH'}</p></div>
              <div><p className="text-xs text-slate-500">Runtime</p><p className="mt-1 font-bold text-amber-300">{model.runtime_status}</p></div>
            </div>
          ) : <p className="mt-4 text-sm text-slate-400">Loading model status...</p>}
          {model && <p className="mt-4 text-xs text-amber-300">AI runtime is not wired into the main backend; no inference result is reported.</p>}
        </div>

        <div className="gridguard-card p-5">
          <h3 className="text-sm font-bold text-white">Layer 3 incidents</h3>
          {incidents.length === 0 ? (
            <p className="mt-4 text-sm text-slate-400">No active unified incidents.</p>
          ) : (
            <div className="mt-3 space-y-2">
              {incidents.map((incident) => (
                <article key={incident.incident_id} className="rounded-lg border border-slate-700 p-3">
                  <div className="flex justify-between gap-3"><span className="text-xs text-slate-400">{incident.incident_id}</span><span className="text-xs font-bold">{incident.current_severity}</span></div>
                  <p className="mt-1 text-xs text-slate-300">{incident.status} · max {incident.max_severity} · critical episodes {incident.critical_episode_count}</p>
                </article>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="gridguard-card p-5">
        <h3 className="text-sm font-bold text-white">Archived demonstration report</h3>
        <p className="mt-1 text-xs text-slate-500">Historical results only; these cases are not being replayed or presented as live detections.</p>
        {cases.length === 0 ? (
          <p className="mt-4 text-sm text-slate-400">No archived cases available.</p>
        ) : (
          <div className="mt-4 flex flex-wrap gap-2">
            {cases.map((item) => (
              <span key={item.case_id} className="rounded-lg border border-pink-400/15 bg-black/30 px-3 py-2 text-xs text-slate-300">
                {item.case_id} · {item.passed === true ? 'Recorded PASS' : item.passed === false ? 'Recorded FAIL' : 'No result'}
              </span>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
