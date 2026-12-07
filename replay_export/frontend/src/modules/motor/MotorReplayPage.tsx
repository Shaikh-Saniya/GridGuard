import React, { useEffect, useState } from 'react';
import { Download, Pause, Play, RotateCcw, Square, Upload } from 'lucide-react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useMotor } from '../../context/MotorContext';
import { MotorSourceBanner } from '../../components/motor/SourceBanner';
import { StatusBadge } from '../../components/StatusBadge';
import { motorApi } from '../../services/motorApi';
import type { MotorRunRecord } from '../../types/motor';

export const MotorReplayPage: React.FC = () => {
  const { motorId, setSource, historyPoints, refreshAll } = useMotor();
  const [runs, setRuns] = useState<MotorRunRecord[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>('');
  const [speed, setSpeed] = useState<number>(2);
  const [activeReplay, setActiveReplay] = useState<Record<string, any> | null>(null);
  const [csvMsg, setCsvMsg] = useState<string | null>(null);
  const [csvErr, setCsvErr] = useState<string | null>(null);

  const loadRuns = async () => {
    const list = await motorApi.listRuns(motorId, undefined, 40);
    setRuns(list);
    if (!selectedRunId && list.length > 0) {
      const candidate = list.find((r) => r.source !== 'REPLAY') || list[0];
      setSelectedRunId(candidate.run_id);
    }
  };

  useEffect(() => {
    void loadRuns();
  }, [motorId]);

  useEffect(() => {
    const poll = () => {
      motorApi.getReplayStatus(motorId).then((res) => {
        setActiveReplay(res.replays?.[0] || null);
      }).catch(() => {});
    };
    poll();
    const id = window.setInterval(poll, 1500);
    return () => window.clearInterval(id);
  }, [motorId]);

  const handleStartReplay = async (runId: string) => {
    setSource('REPLAY');
    const res = await motorApi.startReplay(runId, speed);
    setActiveReplay(res);
    await refreshAll();
  };

  const handleCsvUpload = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    setCsvErr(null);
    setCsvMsg(null);
    try {
      const res = await motorApi.importCsv(file);
      setCsvMsg(`Imported ${res.imported} rows into RECORDED run ${res.run_id}${res.errors.length ? ` (${res.errors.length} row errors)` : ''}`);
      await loadRuns();
      setSelectedRunId(res.run_id);
    } catch (err) {
      setCsvErr(err instanceof Error ? err.message : 'CSV import failed');
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-white">Motor Replay &amp; CSV Lab</h1>
        <p className="text-[12.5px] text-[#98a2b3] mt-0.5">
          Replay historical motor runs chronologically into isolated REPLAY state, and import/export validated CSV datasets.
        </p>
      </div>

      <MotorSourceBanner />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Run Catalog & CSV Import */}
        <div className="lg:col-span-5 eng-panel p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[14px] font-medium text-white">Recorded &amp; Simulated Runs ({runs.length})</h2>
            <label className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-teal-500/15 border border-teal-500/35 text-teal-200 text-[11.5px] cursor-pointer">
              <Upload className="w-3.5 h-3.5" />
              Import CSV
              <input type="file" accept=".csv" onChange={(e) => void handleCsvUpload(e)} className="hidden" />
            </label>
          </div>
          {csvMsg && <div className="text-[11.5px] text-emerald-300">{csvMsg}</div>}
          {csvErr && <div className="text-[11.5px] text-red-300">{csvErr}</div>}

          <div className="max-h-72 overflow-y-auto space-y-1.5">
            {runs.filter((r) => r.source !== 'REPLAY').map((run) => (
              <div
                key={run.run_id}
                onClick={() => setSelectedRunId(run.run_id)}
                className={`p-2.5 rounded border cursor-pointer flex items-center justify-between gap-2 ${
                  selectedRunId === run.run_id
                    ? 'bg-[#1c2533] border-teal-500/50'
                    : 'bg-[#11151c] border-[#242b38] hover:border-[#394357]'
                }`}
              >
                <div className="min-w-0">
                  <div className="mono-num text-[12px] text-white truncate">{run.run_id}</div>
                  <div className="text-[11px] text-[#98a2b3]">
                    {run.scenario || 'telemetry'} · {run.started_at.slice(0, 19).replace('T', ' ')}
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <StatusBadge label={run.source} />
                  <a
                    href={motorApi.getExportCsvUrl(run.run_id)}
                    onClick={(e) => e.stopPropagation()}
                    className="p-1 text-slate-300 hover:text-teal-300"
                    title="Export CSV"
                  >
                    <Download className="w-3.5 h-3.5" />
                  </a>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Replay Controls */}
        <div className="lg:col-span-7 eng-panel p-4 flex flex-col justify-between space-y-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-[14px] font-medium text-white">Replay Controls</h2>
              {activeReplay && <StatusBadge label={String(activeReplay.status || 'running').toUpperCase()} />}
            </div>

            <div className="eng-subpanel p-3 text-[12px] text-slate-300 mono-num">
              Selected Run: {selectedRunId || 'None'}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  disabled={!selectedRunId}
                  onClick={() => void handleStartReplay(selectedRunId)}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded bg-teal-500 text-slate-950 font-medium text-[12.5px] disabled:opacity-40 cursor-pointer"
                >
                  <Play className="w-3.5 h-3.5" />
                  Start Replay
                </button>
                {activeReplay?.status === 'running' ? (
                  <button
                    onClick={() => void motorApi.pauseReplay(activeReplay.replay_run_id).then(setActiveReplay)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#394357] text-slate-200 text-[12.5px] cursor-pointer"
                  >
                    <Pause className="w-3.5 h-3.5" />
                    Pause
                  </button>
                ) : (
                  <button
                    disabled={activeReplay?.status !== 'paused'}
                    onClick={() => void motorApi.resumeReplay(activeReplay!.replay_run_id).then(setActiveReplay)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#394357] text-slate-200 text-[12.5px] disabled:opacity-40 cursor-pointer"
                  >
                    <Play className="w-3.5 h-3.5" />
                    Resume
                  </button>
                )}
                <button
                  disabled={!activeReplay}
                  onClick={() => void motorApi.stopReplay(activeReplay!.replay_run_id).then(setActiveReplay)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#394357] text-slate-200 text-[12.5px] disabled:opacity-40 cursor-pointer"
                >
                  <Square className="w-3.5 h-3.5" />
                  Stop
                </button>
                <button
                  onClick={() => void motorApi.resetReplay(motorId).then(() => { setActiveReplay(null); void refreshAll(); })}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#1b202b] border border-[#394357] text-slate-200 text-[12.5px] cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  Reset
                </button>
              </div>

              <div className="flex items-center gap-1">
                <span className="text-[11.5px] text-[#98a2b3] mr-1">Speed:</span>
                {[1, 2, 5, 10].map((sp) => (
                  <button
                    key={sp}
                    onClick={() => {
                      setSpeed(sp);
                      if (activeReplay?.replay_run_id) {
                        void motorApi.setReplaySpeed(activeReplay.replay_run_id, sp).then(setActiveReplay);
                      }
                    }}
                    className={`px-2 py-1 rounded text-[11.5px] mono-num border cursor-pointer ${
                      speed === sp
                        ? 'bg-teal-500/20 border-teal-500/50 text-teal-200'
                        : 'bg-[#11151c] border-[#282f3d] text-[#98a2b3]'
                    }`}
                  >
                    {sp}x
                  </button>
                ))}
              </div>
            </div>
          </div>

          {activeReplay && (
            <div className="eng-subpanel p-3 text-[12px] mono-num flex items-center justify-between">
              <span>Progress: {activeReplay.processed ?? 0} / {activeReplay.total ?? 0}</span>
              <span>Rule Match: {activeReplay.matches_original_pct != null ? `${activeReplay.matches_original_pct}%` : 'Running...'}</span>
            </div>
          )}
        </div>
      </div>

      {/* Replay Telemetry Chart */}
      <div className="eng-panel p-4">
        <h2 className="text-[14px] font-medium text-white mb-3">Replay Telemetry Stream</h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={historyPoints}>
              <CartesianGrid stroke="#252c38" strokeDasharray="3 3" />
              <XAxis dataKey="timeLabel" stroke="#98a2b3" fontSize={11} />
              <YAxis stroke="#98a2b3" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: '#12161e', border: '1px solid #394357', fontSize: 12 }} />
              <Legend />
              <Line type="monotone" dataKey="t_motor" name="Casing °C" stroke="#f59e0b" dot={false} strokeWidth={2} />
              <Line type="monotone" dataKey="current_mA" name="Current mA" stroke="#38bdf8" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
};
