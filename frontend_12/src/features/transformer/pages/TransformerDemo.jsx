import React, { useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import ReplayControlPanel from '../../../components/ReplayControlPanel';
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
  const [runReport, setRunReport] = useState(null);
  const [running, setRunning] = useState(false);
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

  const runDemo = async () => {
    setRunning(true);
    setError(null);
    try {
      const report = await api.startTransformerDemo({});
      setRunReport(report);
    } catch (err) {
      setError(err.message || 'Transformer demo failed');
    } finally {
      setRunning(false);
    }
  };

  const status = health?.transformer_status || 'NOT_CONNECTED';
  const displayedCases = runReport?.cases || cases;

  return (
    <div className="space-y-6">
      <Header title="Three-Layer Analysis" subtitle="Actual backend status and persisted source events" />

      <ReplayControlPanel />

      {error && (
        <div className="gridguard-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          Backend unavailable: {error}
        </div>
      )}

      <section className="gridguard-card border border-amber-500/25 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="font-semibold text-amber-300">Transformer 25-case demonstration</h3>
          <button
            type="button"
            onClick={runDemo}
            disabled={running}
            className="rounded-lg border border-violet-400/40 bg-violet-500/15 px-4 py-2 text-sm font-semibold text-violet-200 disabled:cursor-wait disabled:opacity-60"
          >
            {running ? 'Running 25 cases…' : 'Run all 25 cases'}
          </button>
        </div>
        <p className="mt-1 text-sm text-slate-300">
          Runs the existing Layer 1, frozen Layer 2, and Layer 3 demonstration pipeline against an isolated database. Results are reported by the backend and do not represent live telemetry.
        </p>
      </section>

      {runReport && (
        <section className={`gridguard-card border-l-4 p-5 ${runReport.all_passed ? 'border-emerald-500' : 'border-red-500'}`}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="font-bold text-white">
                {runReport.all_passed ? 'All 25 cases passed' : 'Demo completed with failing cases'}
              </h3>
              <p className="mt-1 text-xs text-slate-400">
                {runReport.execution_source} · {runReport.database_scope} · {new Date(runReport.generated_at_utc).toLocaleString()}
              </p>
            </div>
            <div className="text-sm font-semibold text-slate-200">
              {runReport.summary?.passed_cases ?? 0} passed · {runReport.summary?.failed_cases ?? 0} failed
            </div>
          </div>
        </section>
      )}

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
            <p className="mt-1 text-xs text-slate-500">Live rule state from the configured Layer 1 engine and persisted backend snapshots.</p>
          </div>
          <span className="text-xs text-amber-300">{loading ? 'Loading' : health?.detection_pipeline_status || 'UNAVAILABLE'}</span>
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
          {model?.runtime_errors?.length > 0 && (
            <p className="mt-4 text-xs text-amber-300">{model.runtime_errors.join('; ')}</p>
          )}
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
        <h3 className="text-sm font-bold text-white">
          {runReport ? 'Actual 25-case run results' : 'Archived demonstration report'}
        </h3>
        <p className="mt-1 text-xs text-slate-500">
          {runReport
            ? 'Per-case output from the backend execution; this isolated run does not alter live incident records.'
            : 'Historical results only; run the demo above to execute the cases again.'}
        </p>
        {displayedCases.length === 0 ? (
          <p className="mt-4 text-sm text-slate-400">No archived cases available.</p>
        ) : (
          <div className="mt-4 space-y-2">
            {displayedCases.map((item) => (
              <details key={item.case_id} className="rounded-lg border border-slate-700 bg-black/20 p-3">
                <summary className="cursor-pointer text-xs text-slate-300">
                  {item.case_id} · {item.passed === true ? 'PASS' : item.passed === false ? 'FAIL' : 'Archived result'}
                  <span className="ml-2 text-slate-500">{item.title}</span>
                </summary>
                <div className="mt-3 grid gap-3 text-xs md:grid-cols-2">
                  <div>
                    <p className="mb-1 font-semibold text-slate-400">Expected</p>
                    <pre className="overflow-auto rounded bg-black/40 p-2 text-slate-300">{JSON.stringify(item.expected, null, 2)}</pre>
                  </div>
                  <div>
                    <p className="mb-1 font-semibold text-slate-400">Actual</p>
                    <pre className="overflow-auto rounded bg-black/40 p-2 text-slate-300">{JSON.stringify(item.actual, null, 2)}</pre>
                  </div>
                </div>
              </details>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
