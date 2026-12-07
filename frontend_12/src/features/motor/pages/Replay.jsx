import React, { useCallback, useEffect, useState } from 'react';
import Header from '../../../components/layout/Header';
import { motorApi } from '../services/motorApi';

export default function MotorReplayPage() {
  const [runs, setRuns] = useState([]);
  const [speed, setSpeed] = useState('1');
  const [activeReplay, setActiveReplay] = useState(null);
  const [startingRunId, setStartingRunId] = useState(null);
  const [error, setError] = useState(null);
  const activeReplayId = activeReplay?.run_id;
  const activeReplayStatus = activeReplay?.status;
  const loadRuns = useCallback(() => {
    motorApi.getRuns()
      .then((items) => setRuns(items || []))
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => { loadRuns(); }, [loadRuns]);

  useEffect(() => {
    if (!activeReplayId || activeReplayStatus !== 'RUNNING') return undefined;
    let cancelled = false;
    const refresh = async () => {
      try {
        const [run, readings] = await Promise.all([
          motorApi.getRun(activeReplayId),
          motorApi.getRunReadings(activeReplayId),
        ]);
        if (!cancelled && run) {
          setActiveReplay((current) => current?.run_id === run.run_id
            ? { ...current, status: run.status, count: readings.length, latest: readings[readings.length - 1] || null }
            : current);
          loadRuns();
        }
      } catch (err) {
        if (!cancelled) setError(err.message);
      }
    };
    refresh();
    const timer = setInterval(refresh, 1000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [activeReplayId, activeReplayStatus, loadRuns]);

  const startReplay = async (run) => {
    setStartingRunId(run.run_id);
    setError(null);
    try {
      const result = await motorApi.replayRun(run.run_id, Number(speed));
      setActiveReplay({
        run_id: result.replay_run_id,
        source_run_id: run.run_id,
        speed_multiplier: result.speed_multiplier,
        status: result.status,
        count: 0,
        latest: null,
      });
      loadRuns();
    } catch (err) {
      setError(err.message);
    } finally {
      setStartingRunId(null);
    }
  };

  return (
    <div className="space-y-6">
      <Header title="Motor Replay" subtitle="Replay a motor run at a selectable playback speed" />
      {error && <div className="gridguard-card p-4 text-red-300">{error}</div>}
      <section className="gridguard-card flex flex-wrap items-center gap-3 p-4">
        <label htmlFor="replay-speed" className="text-sm text-slate-300">Playback speed</label>
        <select
          id="replay-speed"
          value={speed}
          onChange={(event) => setSpeed(event.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        >
          {[1, 2, 3, 5, 10].map((value) => <option key={value} value={value}>{value}x</option>)}
        </select>
        <span className="text-xs text-slate-400">Recorded sample timing is accelerated by the selected multiplier.</span>
      </section>

      {activeReplay && (
        <section className="gridguard-card space-y-3 p-5" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold text-white">Replay {activeReplay.status.toLowerCase()}</h2>
            <span className="text-sm text-purple-300">{activeReplay.speed_multiplier}x</span>
          </div>
          <p className="text-xs text-slate-400">
            Source run {activeReplay.source_run_id} · Replay run {activeReplay.run_id}
          </p>
          {activeReplay.status === 'RUNNING' && <p className="text-sm text-slate-300">Processed {activeReplay.count || 0} samples…</p>}
          {activeReplay.status === 'FAILED' && <p className="text-sm text-red-300">Replay failed. Check the backend log for details.</p>}
          {activeReplay.latest && (
            <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              <span className="text-slate-400">Motor temp <strong className="text-white">{activeReplay.latest.t_motor ?? '--'} °C</strong></span>
              <span className="text-slate-400">Ambient <strong className="text-white">{activeReplay.latest.t_amb ?? '--'} °C</strong></span>
              <span className="text-slate-400">Current <strong className="text-white">{activeReplay.latest.current_mA ?? '--'} mA</strong></span>
              <span className="text-slate-400">Samples <strong className="text-white">{activeReplay.count}</strong></span>
            </div>
          )}
        </section>
      )}

      <section className="space-y-3">
        <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300">Available source runs</h2>
        {runs.length === 0
          ? <div className="gridguard-card p-6 text-slate-400">No runs available for replay. Start or import a run first.</div>
          : runs.map((run) => (
            <article key={run.run_id} className="gridguard-card flex flex-wrap items-center justify-between gap-3 p-4">
              <div>
                <p className="text-sm font-medium text-white">{run.run_id}</p>
                <p className="mt-1 text-xs text-slate-400">{run.source} · {run.status} · Motor {run.motor_id}</p>
              </div>
              <button
                type="button"
                onClick={() => startReplay(run)}
                disabled={Boolean(startingRunId) || run.source === 'REPLAY'}
                className="rounded-lg bg-purple-500/20 px-4 py-2 text-sm text-purple-200 hover:bg-purple-500/30 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {startingRunId === run.run_id ? 'Starting…' : run.source === 'REPLAY' ? 'Replay run' : `Replay at ${speed}x`}
              </button>
            </article>
          ))}
      </section>
    </div>
  );
}
