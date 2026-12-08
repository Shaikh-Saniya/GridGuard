import React, { useEffect, useState } from 'react';
import TopBar from '../components/layout/TopBar';
import ReplayControlPanel from '../components/ReplayControlPanel';
import { api } from '../services/api';

const severityStyle = {
  NORMAL: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  WARNING: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  CRITICAL: 'border-red-500/40 bg-red-500/10 text-red-300',
  NOT_EVALUATED: 'border-slate-600 bg-slate-800/60 text-slate-400',
  NOT_CONNECTED: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
};

export default function TransformerDemo({ onMenuClick }) {
  const [cases, setCases] = useState([]);
  const [health, setHealth] = useState(null);
  const [rules, setRules] = useState([]);
  const [model, setModel] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [runReport, setRunReport] = useState(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState(null);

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
    <div className="space-y-5">
      <TopBar
        titleWhite="Three-Layer"
        titleAccent="Analysis"
        subtitle="Layer 1 rules, frozen Layer 2 LSTM-VAE status, Layer 3 incidents, and 25-case runner"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />

      <ReplayControlPanel />

      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          Backend unavailable: {error}
        </div>
      )}

      <section className="gg-card border border-amber-500/25 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold text-amber-300">Transformer 25-case demonstration</h3>
            <p className="mt-1 text-xs text-[#8E8999]">
              Runs Layer 1, frozen Layer 2, and Layer 3 against an isolated database.
            </p>
          </div>
          <button
            type="button"
            onClick={runDemo}
            disabled={running}
            className="rounded-full px-4 py-2 text-xs font-semibold gg-btn-primary cursor-pointer disabled:opacity-50"
          >
            {running ? 'Running 25 cases…' : 'Run all 25 cases'}
          </button>
        </div>
      </section>

      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="gg-card p-5">
          <p className="text-xs text-[#8E8999]">Transformer status</p>
          <p className={`mt-2 inline-block rounded-full border px-3 py-1 text-xs font-medium ${severityStyle[status] || severityStyle.NOT_CONNECTED}`}>
            {status}
          </p>
        </div>
        <div className="gg-card p-5">
          <p className="text-xs text-[#8E8999]">Frozen Layer 2 runtime</p>
          <p className="mt-2 text-lg font-semibold text-white">{model?.runtime_status || 'UNAVAILABLE'}</p>
          <p className="mt-1 text-xs text-[#8E8999]">Artifact: {model?.artifact_status || 'UNAVAILABLE'}</p>
        </div>
        <div className="gg-card p-5">
          <p className="text-xs text-[#8E8999]">Active Layer 3 incidents</p>
          <p className="mt-2 text-2xl font-semibold text-white tabular-nums">{incidents.length}</p>
        </div>
      </section>

      <section className="gg-card p-5 space-y-3">
        <h3 className="text-sm font-medium text-white">Layer 1 rule status ({rules.length})</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {rules.map((rule) => (
            <div key={rule.rule_id} className="gg-card-inner p-3.5 flex items-center justify-between gap-2">
              <div>
                <p className="text-xs font-semibold text-white">{rule.rule_id} · {rule.rule_name}</p>
                <p className="text-[11px] text-[#8E8999] mt-0.5">{rule.physical_predicate?.parameter}</p>
              </div>
              <span className={`px-2.5 py-0.5 rounded-full border text-[11px] ${severityStyle[rule.status] || severityStyle.NOT_EVALUATED}`}>
                {rule.status}
              </span>
            </div>
          ))}
        </div>
      </section>

      {displayedCases.length > 0 && (
        <section className="gg-card p-5 space-y-3">
          <h3 className="text-sm font-medium text-white">25-Case Verification Matrix ({displayedCases.length})</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2.5 max-h-80 overflow-auto">
            {displayedCases.map((c) => (
              <div key={c.case_id} className="gg-card-inner p-3 text-xs flex items-center justify-between gap-2">
                <div>
                  <p className="font-semibold text-white">{c.case_id}</p>
                  <p className="text-[#8E8999] truncate max-w-[14rem]">{c.title}</p>
                </div>
                <span className={`px-2 py-0.5 rounded-full text-[10px] ${c.passed ? 'gg-badge-normal' : 'gg-badge-critical'}`}>
                  {c.passed ? 'PASS' : 'FAIL'}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
