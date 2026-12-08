import React, { useCallback, useEffect, useState } from 'react';
import { Pause, Play, RotateCcw, Square } from 'lucide-react';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';

export default function MotorReplayPage({ onMenuClick }) {
  const [runs, setRuns] = useState([]);
  const [speed, setSpeed] = useState('1');
  const [activeReplay, setActiveReplay] = useState(null);
  const [startingRunId, setStartingRunId] = useState(null);
  const [error, setError] = useState(null);

  const activeReplayId = activeReplay?.run_id;
  const activeReplayStatus = (activeReplay?.status || '').toUpperCase();

  const loadRuns = useCallback(() => {
    motorApi.getRuns()
      .then((items) => setRuns(items || []))
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  useEffect(() => {
    if (!activeReplayId || activeReplayStatus !== 'RUNNING') return undefined;
    let cancelled = false;
    const refresh = async () => {
      try {
        const [run, readings, statusList] = await Promise.all([
          motorApi.getRun(activeReplayId),
          motorApi.getRunReadings(activeReplayId),
          motorApi.getReplayStatus().catch(() => ({ replays: [] })),
        ]);
        if (!cancelled && run) {
          const liveInfo = (statusList.replays || []).find((r) => r.replay_run_id === run.run_id);
          setActiveReplay((current) =>
            current?.run_id === run.run_id
              ? {
                  ...current,
                  status: liveInfo?.status ? liveInfo.status.toUpperCase() : run.status,
                  count: readings.length,
                  latest: readings[readings.length - 1] || null,
                  matches_original_pct: liveInfo?.matches_original_pct ?? current.matches_original_pct,
                }
              : current
          );
          loadRuns();
        }
      } catch (err) {
        if (!cancelled) setError(err.message);
      }
    };
    refresh();
    const timer = window.setInterval(refresh, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeReplayId, activeReplayStatus, loadRuns]);

  const startReplay = async (run) => {
    setStartingRunId(run.run_id);
    setError(null);
    try {
      const result = await motorApi.replayRun(run.run_id, Number(speed), false);
      setActiveReplay({
        run_id: result.replay_run_id,
        source_run_id: run.run_id,
        speed_multiplier: result.speed_multiplier,
        status: (result.status || 'RUNNING').toUpperCase(),
        count: result.processed || 0,
        latest: null,
        matches_original_pct: result.matches_original_pct ?? null,
      });
      loadRuns();
    } catch (err) {
      setError(err.message);
    } finally {
      setStartingRunId(null);
    }
  };

  const controlReplay = async (fn) => {
    if (!activeReplayId) return;
    try {
      const res = await fn(activeReplayId);
      setActiveReplay((prev) =>
        prev ? { ...prev, status: (res.status || prev.status).toUpperCase() } : prev
      );
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Replay"
        subtitle="Replay a recorded or simulated motor run in isolated REPLAY mode"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          {error}
        </div>
      )}

      <section className="gg-card flex flex-wrap items-center gap-3 p-4">
        <label htmlFor="replay-speed" className="text-sm text-[#D8D3E0]">Playback speed</label>
        <select
          id="replay-speed"
          value={speed}
          onChange={(event) => {
            setSpeed(event.target.value);
            if (activeReplayId && activeReplayStatus === 'RUNNING') {
              motorApi.setReplaySpeed(activeReplayId, Number(event.target.value)).catch(() => null);
            }
          }}
          className="rounded-lg border border-white/15 bg-black/50 px-3 py-2 text-sm text-white"
        >
          {[1, 2, 3, 5, 10].map((value) => (
            <option key={value} value={value}>{value}x</option>
          ))}
        </select>
        <span className="text-xs text-[#8E8999]">Recorded sample timing is accelerated by the selected multiplier.</span>
      </section>

      {activeReplay && (
        <section className="gg-card-glow-plum space-y-3 p-5" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-semibold text-white">Replay {activeReplayStatus}</h2>
              <p className="text-xs text-[#8E8999] mt-0.5">
                Source {activeReplay.source_run_id} · Replay {activeReplay.run_id}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => controlReplay(motorApi.pauseReplay)}
                disabled={activeReplayStatus !== 'RUNNING'}
                className="rounded-lg border border-white/15 p-2 text-white disabled:opacity-40 cursor-pointer"
                aria-label="Pause motor replay"
              >
                <Pause className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => controlReplay(motorApi.resumeReplay)}
                disabled={activeReplayStatus !== 'PAUSED'}
                className="rounded-lg border border-white/15 p-2 text-white disabled:opacity-40 cursor-pointer"
                aria-label="Resume motor replay"
              >
                <Play className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => controlReplay(motorApi.stopReplay)}
                disabled={!['RUNNING', 'PAUSED'].includes(activeReplayStatus)}
                className="rounded-lg border border-white/15 p-2 text-white disabled:opacity-40 cursor-pointer"
                aria-label="Stop motor replay"
              >
                <Square className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => motorApi.resetReplay('motor-A').then(() => setActiveReplay(null)).catch((e) => setError(e.message))}
                className="rounded-lg border border-white/15 p-2 text-white cursor-pointer"
                aria-label="Reset motor replay"
              >
                <RotateCcw className="w-4 h-4" />
              </button>
            </div>
          </div>

          {activeReplay.matches_original_pct != null && (
            <p className="text-xs text-[#6FCF97]">Rule evaluation match vs original: {activeReplay.matches_original_pct}%</p>
          )}

          {activeReplay.latest && (
            <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              <div className="gg-card-inner p-3">
                <p className="text-[11px] text-[#8E8999]">Motor temp</p>
                <p className="text-white font-semibold mt-0.5">{activeReplay.latest.t_motor ?? '--'} °C</p>
              </div>
              <div className="gg-card-inner p-3">
                <p className="text-[11px] text-[#8E8999]">Ambient</p>
                <p className="text-white font-semibold mt-0.5">{activeReplay.latest.t_amb ?? '--'} °C</p>
              </div>
              <div className="gg-card-inner p-3">
                <p className="text-[11px] text-[#8E8999]">Current</p>
                <p className="text-white font-semibold mt-0.5">{activeReplay.latest.current_mA ?? '--'} mA</p>
              </div>
              <div className="gg-card-inner p-3">
                <p className="text-[11px] text-[#8E8999]">Samples</p>
                <p className="text-white font-semibold mt-0.5">{activeReplay.count}</p>
              </div>
            </div>
          )}
        </section>
      )}

      <section className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-[#8E8999]">Available source runs</h2>
        {runs.length === 0 ? (
          <div className="gg-card p-6 text-sm text-[#8E8999]">No runs available for replay. Start a simulation or ingest data first.</div>
        ) : (
          runs.map((run) => (
            <article key={run.run_id} className="gg-card flex flex-wrap items-center justify-between gap-3 p-4">
              <div>
                <p className="text-sm font-medium text-white">{run.run_id}</p>
                <p className="mt-1 text-xs text-[#8E8999]">{run.source} · {run.status} · Motor {run.motor_id}</p>
              </div>
              <button
                type="button"
                onClick={() => startReplay(run)}
                disabled={startingRunId === run.run_id}
                className="px-4 py-1.5 rounded-full text-xs font-medium gg-btn-primary cursor-pointer disabled:opacity-50"
              >
                {startingRunId === run.run_id ? 'Starting…' : 'Replay'}
              </button>
            </article>
          ))
        )}
      </section>
    </div>
  );
}
