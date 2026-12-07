import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Gauge, Pause, Play, RotateCcw, SkipForward, Square } from 'lucide-react';
import { api } from '../services/apiClient';

const SPEED_FALLBACK = ['0.5x', '1x', '2x', '5x', 'fast'];
const STORAGE_KEY = 'gridguard_transformer_replay_run';
const TERMINAL_STATUSES = ['COMPLETED', 'STOPPED', 'FAILED', 'FAILED(worker_lost)'];

export default function ReplayControlPanel() {
  const [cases, setCases] = useState([]);
  const [speeds, setSpeeds] = useState(SPEED_FALLBACK);
  const [caseId, setCaseId] = useState('');
  const [speed, setSpeed] = useState('1x');
  const [runId, setRunId] = useState('');
  const [run, setRun] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const pollingRef = useRef(false);

  const selectedCase = cases.find((item) => item.case_id === caseId);

  const refreshRun = useCallback(async (id, afterSeq = 0) => {
    const [status, eventPage] = await Promise.all([
      api.getReplayStatus(id),
      api.getReplayEvents(id, afterSeq),
    ]);
    setRun(status);
    if (status.speed) setSpeed(status.speed);
    if (eventPage.events?.length) {
      setEvents((current) => {
        const existingSeqs = new Set(current.map((event) => event.seq));
        return [
          ...current,
          ...eventPage.events.filter((event) => !existingSeqs.has(event.seq)),
        ].sort((first, second) => first.seq - second.seq);
      });
      const lastSeq = Math.max(
        Number(localStorage.getItem(`${STORAGE_KEY}:${id}:seq`) || 0),
        eventPage.events[eventPage.events.length - 1].seq,
      );
      localStorage.setItem(`${STORAGE_KEY}:${id}:seq`, String(lastSeq));
    }
    return status;
  }, []);

  useEffect(() => {
    let active = true;
    const loadInitial = async () => {
      try {
        const [inventory, savedRunId] = await Promise.all([
          api.getReplayCases(),
          Promise.resolve(localStorage.getItem(STORAGE_KEY)),
        ]);
        if (!active) return;
        const loadedCases = inventory.cases || [];
        setCases(loadedCases);
        setSpeeds(inventory.speed_options?.length ? inventory.speed_options : SPEED_FALLBACK);
        setCaseId(loadedCases.find((item) => item.replayable)?.case_id || '');
        if (savedRunId) {
          const lastSeq = Number(localStorage.getItem(`${STORAGE_KEY}:${savedRunId}:seq`) || 0);
          setRunId(savedRunId);
          await refreshRun(savedRunId, lastSeq);
        }
        setError('');
      } catch (err) {
        if (active) setError(err.message || 'Could not load replay cases from the backend.');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadInitial();
    return () => { active = false; };
  }, [refreshRun]);

  useEffect(() => {
    if (!runId) return undefined;
    let active = true;
    const poll = async () => {
      if (pollingRef.current) return;
      pollingRef.current = true;
      try {
        const latestSeq = Number(localStorage.getItem(`${STORAGE_KEY}:${runId}:seq`) || 0);
        await refreshRun(runId, latestSeq);
        if (active) setError('');
      } catch (err) {
        if (active) setError(err.message || 'Replay status could not be refreshed.');
      } finally {
        pollingRef.current = false;
      }
    };
    const timer = window.setInterval(poll, 1000);
    poll();
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [refreshRun, runId]);

  const perform = async (action) => {
    if (!runId || working) return;
    setWorking(true);
    setError('');
    try {
      await action(runId);
      const lastSeq = Number(localStorage.getItem(`${STORAGE_KEY}:${runId}:seq`) || 0);
      await refreshRun(runId, lastSeq);
    } catch (err) {
      setError(err.message || 'Replay action failed.');
    } finally {
      setWorking(false);
    }
  };

  const start = async () => {
    if (!selectedCase?.replayable || working) return;
    setWorking(true);
    setError('');
    try {
      const started = await api.startReplay({ case_id: caseId, device_id: 'T1', speed });
      localStorage.setItem(STORAGE_KEY, started.run_id);
      localStorage.setItem(`${STORAGE_KEY}:${started.run_id}:seq`, '0');
      setEvents([]);
      setRunId(started.run_id);
      setRun(started);
      await refreshRun(started.run_id, 0);
    } catch (err) {
      setError(err.message || 'Could not start replay.');
    } finally {
      setWorking(false);
    }
  };

  const reset = async () => {
    await perform(api.resetReplay);
    setEvents([]);
    if (runId) localStorage.setItem(`${STORAGE_KEY}:${runId}:seq`, '0');
  };

  const isActive = ['RUNNING', 'PAUSED', 'STEPPING'].includes(run?.status);
  const canResume = run?.status === 'PAUSED' || run?.status === 'FAILED(worker_lost)';
  const recoveringWorker = run?.status === 'FAILED(worker_lost)';
  const canStart = !isActive && selectedCase?.replayable;
  const changeSpeed = async (event) => {
    const nextSpeed = event.target.value;
    setSpeed(nextSpeed);
    if (!runId || !run || TERMINAL_STATUSES.includes(run.status)) return;
    setWorking(true);
    setError('');
    try {
      await api.setReplaySpeed(runId, nextSpeed);
      await refreshRun(runId, Number(localStorage.getItem(`${STORAGE_KEY}:${runId}:seq`) || 0));
    } catch (err) {
      setError(err.message || 'Could not change replay speed.');
    } finally {
      setWorking(false);
    }
  };
  const progress = run?.total_readings
    ? Math.min(100, (run.processed_readings / run.total_readings) * 100)
    : 0;

  return (
    <section className="rounded-2xl border border-violet-500/25 bg-black/30 p-5 text-slate-200">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-white">Transformer replay</h3>
          <p className="mt-1 text-xs text-slate-400">
            Backend replay is isolated from live telemetry. Event history reconnects from its last sequence.
          </p>
        </div>
        <span className="rounded-full border border-violet-400/30 px-3 py-1 text-xs text-violet-200">
          {run?.status || 'IDLE'}
        </span>
      </div>

      {error && (
        <div role="alert" className="mt-4 rounded-lg border border-red-500/40 bg-red-950/30 p-3 text-sm text-red-200">
          {error}
        </div>
      )}

      <div className="mt-4 grid gap-3 md:grid-cols-[minmax(0,1fr)_auto_auto]">
        <label className="text-xs text-slate-400">
          Source case
          <select
            value={caseId}
            onChange={(event) => setCaseId(event.target.value)}
            disabled={isActive || loading}
            className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            {cases.map((item) => (
              <option key={item.case_id} value={item.case_id} disabled={!item.replayable}>
                {item.case_id} · {item.replayable ? `${item.source_readings} readings` : 'source unavailable'}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-slate-400">
          <span className="flex items-center gap-1"><Gauge size={13} /> Speed</span>
          <select
            value={speed}
            onChange={changeSpeed}
            disabled={working}
            className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            {speeds.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <div className="flex items-end gap-2">
          <button type="button" onClick={start} disabled={!canStart || working || loading}
            className="inline-flex items-center gap-2 rounded-lg bg-violet-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">
            <Play size={15} /> Start
          </button>
          <button type="button" onClick={() => perform(api.pauseReplay)} disabled={run?.status !== 'RUNNING' || working}
            className="rounded-lg border border-slate-700 p-2 disabled:opacity-40" aria-label="Pause replay"><Pause size={16} /></button>
          <button type="button" onClick={() => perform(api.resumeReplay)} disabled={!canResume || working}
            className="rounded-lg border border-slate-700 p-2 disabled:opacity-40" aria-label={recoveringWorker ? 'Recover replay' : 'Resume replay'}><Play size={16} /></button>
          <button type="button" onClick={() => perform(api.stepReplay)} disabled={run?.status !== 'PAUSED' || working}
            className="rounded-lg border border-slate-700 p-2 disabled:opacity-40" aria-label="Step replay"><SkipForward size={16} /></button>
          <button type="button" onClick={() => perform(api.stopReplay)} disabled={!isActive || working}
            className="rounded-lg border border-slate-700 p-2 disabled:opacity-40" aria-label="Stop replay"><Square size={15} /></button>
          <button type="button" onClick={reset} disabled={!runId || isActive || working}
            className="rounded-lg border border-slate-700 p-2 disabled:opacity-40" aria-label="Reset replay"><RotateCcw size={15} /></button>
        </div>
      </div>

      {selectedCase && !selectedCase.replayable && (
        <p className="mt-3 text-xs text-amber-300">
          {selectedCase.source_error?.message || 'This configured case has no source CSV and cannot be replayed as sensor telemetry.'}
        </p>
      )}
      {cases.some((item) => !item.replayable) && (
        <details className="mt-3 rounded-lg border border-amber-500/20 bg-amber-500/5 p-3">
          <summary className="cursor-pointer text-xs font-medium text-amber-200">
            Cases blocked by unavailable source data ({cases.filter((item) => !item.replayable).length})
          </summary>
          <ul className="mt-2 space-y-2">
            {cases.filter((item) => !item.replayable).map((item) => (
              <li key={item.case_id} className="text-xs text-slate-400">
                <span className="font-semibold text-amber-200">{item.case_id}: </span>
                {item.source_error?.message || 'No original sensor source is configured.'}
              </li>
            ))}
          </ul>
        </details>
      )}
      {!loading && cases.length === 0 && (
        <p className="mt-3 text-xs text-slate-400">No replay cases were returned by the backend.</p>
      )}

      {run && (
        <div className="mt-4">
          {recoveringWorker && (
            <p className="mb-2 text-xs text-amber-300">
              Worker loss detected. Resume rebuilds the frozen Layer 2 buffer from persisted replay events and continues at the saved reading index.
            </p>
          )}
          <div className="flex flex-wrap justify-between gap-2 text-xs text-slate-400">
            <span>{run.case_id} · {run.run_id} · {run.speed}</span>
            <span>{run.processed_readings || 0} / {run.total_readings || 0} readings · {run.valid_readings || 0} valid</span>
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-800">
            <div className="h-full bg-violet-500 transition-all" style={{ width: `${progress}%` }} />
          </div>
          {run.error_message && <p className="mt-2 text-xs text-red-300">{run.error_code}: {run.error_message}</p>}
        </div>
      )}

      <div className="mt-5">
        <div className="mb-2 flex items-center justify-between">
          <h4 className="text-sm font-medium text-white">Replay event stream</h4>
          <span className="text-xs text-slate-500">{events.length} received</span>
        </div>
        {events.length === 0 ? (
          <p className="rounded-lg border border-slate-800 p-3 text-xs text-slate-500">
            {runId ? 'Waiting for replay events…' : 'Start a replay to view persisted backend events.'}
          </p>
        ) : (
          <div className="max-h-64 space-y-2 overflow-auto">
            {events.slice(-50).reverse().map((event) => (
              <article key={`${event.run_id || runId}-${event.seq}`} className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="font-semibold text-violet-200">#{event.seq} · {event.event_type}</span>
                  <span className="text-slate-500">{event.source_timestamp || event.processed_at}</span>
                </div>
                <p className="mt-1 text-slate-400">
                  {event.layer_source || 'TELEMETRY'}{event.rule_id ? ` · ${event.rule_id}` : ''}{event.severity ? ` · ${event.severity}` : ''}
                </p>
              </article>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
