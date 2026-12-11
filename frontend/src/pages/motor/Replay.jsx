import React, { useCallback, useEffect, useState } from 'react';
import { Pause, Play, RotateCcw, Square } from 'lucide-react';
import TopBar from '../../components/layout/TopBar';
import { motorApi } from '../../services/motor_api';
import { formatMotorNumber } from '../../utils/motorReadings';

export default function MotorReplayPage({ onMenuClick }) {
  const [runs, setRuns] = useState([]);
  const [speed, setSpeed] = useState('1');
  const [activeReplay, setActiveReplay] = useState(null);
  const [startingRunId, setStartingRunId] = useState(null);
  const [error, setError] = useState(null);
  const [liveStatus, setLiveStatus] = useState(null);
  const [replayRules, setReplayRules] = useState([]);
  const [replayHealth, setReplayHealth] = useState(null);

  const activeReplayId = activeReplay?.run_id;
  const activeReplayStatus = (activeReplay?.status || '').toUpperCase();
  const liveActive = Boolean(liveStatus?.live_active);

  const loadRuns = useCallback(() => {
    // Only runs whose source can actually be replayed. Previous REPLAY runs
    // are excluded: the backend replay worker never re-reads REPLAY-source
    // rows, so offering them only produced "source run not found" errors.
    motorApi.getRuns()
      .then((items) => setRuns((items || []).filter((r) => r.source !== 'REPLAY')))
      .catch((err) => setError(err.message));
  }, []);

  const loadLiveStatus = useCallback(() => {
    motorApi.getLiveStatus('motor-A')
      .then(setLiveStatus)
      .catch(() => setLiveStatus(null));
  }, []);

  const loadReplayRules = useCallback(() => {
    motorApi.getRules('motor-A', 'REPLAY')
      .then(setReplayRules)
      .catch(() => setReplayRules([]));
    motorApi.getHealth('motor-A', 'REPLAY')
      .then((h) => setReplayHealth(h?.latest || h?.history?.[0] || null))
      .catch(() => setReplayHealth(null));
  }, []);

  useEffect(() => {
    loadRuns();
    loadLiveStatus();
    loadReplayRules();
  }, [loadRuns, loadLiveStatus, loadReplayRules]);

  // Live ESP32 priority: poll the authoritative backend freshness endpoint and
  // refresh whenever it changes; replay is disabled while live data streams.
  useEffect(() => {
    const timer = window.setInterval(loadLiveStatus, 3000);
    return () => window.clearInterval(timer);
  }, [loadLiveStatus]);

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
                  suspension_reason: liveInfo?.suspension_reason || current.suspension_reason,
                }
              : current
          );
          loadRuns();
          loadReplayRules();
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
  }, [activeReplayId, activeReplayStatus, loadRuns, loadReplayRules]);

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

      {liveActive && (
        <div role="status" className="gg-card border-l-4 border-amber-400 p-4 text-sm text-amber-200">
          <p className="font-semibold text-amber-100">
            Live ESP32 sensor readings are currently active
            {liveStatus?.last_live_ts ? ` (last reading ${new Date(liveStatus.last_live_ts).toLocaleTimeString()})` : ''}.
          </p>
          <p className="mt-1 text-xs text-amber-200/90">
            Motor replay is suspended because live ESP32 sensor readings are currently active. Live monitoring has priority.
            Replay controls are disabled until live readings stop for at least {liveStatus?.window_s ?? 45} seconds.
          </p>
        </div>
      )}

      {activeReplayStatus === 'SUSPENDED' && (
        <div role="alert" className="gg-card border-l-4 border-amber-400 p-4 text-sm text-amber-200">
          <p className="font-semibold text-amber-100">Replay suspended — live monitoring has priority.</p>
          <p className="mt-1 text-xs text-amber-200/90">
            {activeReplay.suspension_reason ||
              'Motor replay is suspended because live ESP32 sensor readings are currently active. Live monitoring has priority.'}
            {` Processed ${activeReplay.count ?? 0} readings before suspension; the completed replay history is preserved.`}
          </p>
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
                <p className="text-white font-semibold mt-0.5">{formatMotorNumber(activeReplay.latest.t_motor)} °C</p>
              </div>
              <div className="gg-card-inner p-3">
                <p className="text-[11px] text-[#8E8999]">Ambient</p>
                <p className="text-white font-semibold mt-0.5">{formatMotorNumber(activeReplay.latest.t_amb)} °C</p>
              </div>
              <div className="gg-card-inner p-3">
                <p className="text-[11px] text-[#8E8999]">Current</p>
                <p className="text-white font-semibold mt-0.5">{formatMotorNumber(activeReplay.latest.current_mA)} mA</p>
              </div>
              <div className="gg-card-inner p-3">
                <p className="text-[11px] text-[#8E8999]">Samples</p>
                <p className="text-white font-semibold mt-0.5">{activeReplay.count}</p>
              </div>
            </div>
          )}

          {/* Six-rule replay results (R1–R7, evaluated by the existing Motor rule engine) */}
          {(activeReplayStatus === 'RUNNING' || activeReplayStatus === 'PAUSED' || activeReplayStatus === 'COMPLETED' || activeReplayStatus === 'SUSPENDED') && replayRules.length > 0 && (
            <div className="mt-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-white">Rule evaluation (source: REPLAY)</h3>
                {replayHealth && (
                  <span className="text-xs text-[#D8D3E0]">
                    Health {replayHealth.score != null ? replayHealth.score : '--'} / 100 ·{' '}
                    <span className={
                      replayHealth.band === 'Critical' ? 'text-[#E5808A]'
                        : replayHealth.band === 'Warning' ? 'text-[#D9A75A]' : 'text-[#6FCF97]'
                    }>
                      {replayHealth.band || '—'}
                    </span>
                    {replayHealth.provisional ? ' · provisional (cold start)' : ''}
                  </span>
                )}
              </div>
              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {replayRules.map((rule) => {
                  const unavailable = rule.status === 'UNAVAILABLE' || rule.status === 'NOT_EVALUATED';
                  const triggered = rule.status === 'TRIGGERED';
                  return (
                    <div
                      key={rule.rule_id}
                      className={`rounded-lg border p-3 text-xs ${
                        triggered
                          ? (rule.level === 'Critical'
                            ? 'border-red-400/40 bg-red-950/30 text-red-100'
                            : 'border-amber-400/40 bg-amber-950/20 text-amber-100')
                          : unavailable
                            ? 'border-white/10 bg-black/20 text-[#8E8999]'
                            : 'border-emerald-400/25 bg-emerald-950/15 text-emerald-100'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">{rule.rule_id}</span>
                        <span className="font-medium">
                          {unavailable ? 'NOT_EVALUATED' : (rule.level || rule.status)}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] opacity-80">
                        {unavailable
                          ? (rule.reason || 'Insufficient history — not evaluated yet')
                          : `${rule.reason || ''}${rule.value != null ? ` (value ${Number(rule.value).toFixed(2)})` : ''}`}
                      </p>
                    </div>
                  );
                })}
              </div>
              <p className="mt-2 text-[11px] text-[#8E8999]">
                Rules needing long history (R5 cooling episodes, R7 degree-minutes over a 60-minute window) correctly
                show NOT_EVALUATED until enough replay samples accumulate — they are never reported as normal without data.
              </p>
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
                disabled={startingRunId === run.run_id || liveActive}
                title={liveActive ? 'Live ESP32 sensors are active — replay is unavailable.' : undefined}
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
