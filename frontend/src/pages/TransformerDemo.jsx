import React, { useEffect, useState } from 'react';
import TopBar from '../components/layout/TopBar';
import TransformerAnomalyFrame from '../components/TransformerAnomalyFrame';

import { useActiveReplay } from '../context/ActiveReplayContext';
import { api } from '../services/api';

const severityStyle = {
  NORMAL: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  WARNING: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  CRITICAL: 'border-red-500/40 bg-red-500/10 text-red-300',
  NOT_EVALUATED: 'border-slate-600 bg-slate-800/60 text-slate-400',
  NOT_CONNECTED: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
};

export default function TransformerDemo({ onMenuClick }) {
  const replay = useActiveReplay();
  const [cases, setCases] = useState([]);
  const [health, setHealth] = useState(null);
  const [rules, setRules] = useState([]);
  const [model, setModel] = useState(null);
  const [incidents, setIncidents] = useState([]);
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
    const timer = window.setInterval(loadSnapshot, 4000);
    return () => window.clearInterval(timer);
  }, []);

  const status = health?.transformer_status || 'NOT_CONNECTED';
  const displayedCases = cases;

  return (
    <TransformerAnomalyFrame>
    <div className="space-y-5">
      <TopBar
        titleWhite="Three-Layer"
        titleAccent="Analysis"
        subtitle="Layer 1 rules, frozen Layer 2 LSTM-VAE status, and Layer 3 incidents from active Simulation & Replay"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />

      {(replay?.activeRunId || health?.case_id) && (
        <section className="gg-card border border-violet-500/25 p-4 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-300">
          <span>
            Active replay source: <strong className="text-white">{replay?.activeCaseId || health?.case_id}</strong>
            {' '}· Run <span className="text-slate-400">{replay?.activeRunId || health?.run_id}</span>
            {' '}· Status <span className="text-violet-300">{replay?.status || health?.replay_status}</span>
          </span>
          {replay?.activeRunId && (
            <span className="text-slate-400 tabular-nums">
              {replay.currentIndex} / {replay.totalReadings} readings
            </span>
          )}
        </section>
      )}

      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          Backend unavailable: {error}
        </div>
      )}

      <section className="gg-card border border-amber-500/25 p-5">
        <div>
          <h3 className="font-semibold text-amber-300">25-case verification matrix (archived scenario results)</h3>
          <p className="mt-1 text-xs text-[#8E8999]">
            These results were produced by the offline 25-case scenario runner and stored in
            <code className="mx-1 rounded bg-black/40 px-1">baseline_precheck/phase6_25_case_demo.json</code>.
            The values below are therefore read-only reference evidence. To execute a case against the
            live pipeline, open <strong className="text-white">Simulation &amp; Replay</strong> and start a replay.
          </p>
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
    </TransformerAnomalyFrame>
  );
}
