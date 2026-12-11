import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Gauge, Pause, Play, RotateCcw, SkipForward, Square } from 'lucide-react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useActiveReplay } from '../context/ActiveReplayContext';
import { api } from '../services/api';

const SPEED_FALLBACK = ['0.5x', '1x', '2x', '5x', 'fast'];
const STORAGE_KEY = 'gridguard_transformer_replay_run';
const TERMINAL_STATUSES = ['COMPLETED', 'STOPPED', 'FAILED', 'FAILED(worker_lost)'];

export default function ReplayControlPanel({ onReplayChange }) {
  const replayCtx = useActiveReplay();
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
  const [uploadFile, setUploadFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState(null);
  const [uploadError, setUploadError] = useState('');
  const pollingRef = useRef(false);

  const selectedCase = cases.find((item) => item.case_id === caseId);

  const reloadCases = useCallback(async (selectCaseId = null) => {
    const inventory = await api.getReplayCases();
    const loadedCases = inventory.cases || [];
    setCases(loadedCases);
    setSpeeds(inventory.speed_options?.length ? inventory.speed_options : SPEED_FALLBACK);
    if (selectCaseId && loadedCases.some((item) => item.case_id === selectCaseId)) {
      setCaseId(selectCaseId);
    }
    return loadedCases;
  }, []);

  const handleUpload = useCallback(async () => {
    if (!uploadFile || uploading) return;
    setUploading(true);
    setUploadError('');
    setUploadResult(null);
    try {
      const result = await api.uploadReplayCsv(uploadFile);
      setUploadResult(result.case);
      await reloadCases(result.case?.case_id);
    } catch (err) {
      setUploadError(err.message || 'CSV upload failed.');
    } finally {
      setUploading(false);
    }
  }, [uploadFile, uploading, reloadCases]);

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
    onReplayChange?.(status);
    return status;
  }, [onReplayChange]);

  useEffect(() => {
    let active = true;
    const loadInitial = async () => {
      try {
        const [inventory, activeInfo, savedRunId] = await Promise.all([
          api.getReplayCases(),
          api.getActiveReplay('T1').catch(() => null),
          Promise.resolve(localStorage.getItem(STORAGE_KEY)),
        ]);
        if (!active) return;
        const loadedCases = inventory.cases || [];
        setCases(loadedCases);
        setSpeeds(inventory.speed_options?.length ? inventory.speed_options : SPEED_FALLBACK);
        const backendRun = activeInfo?.run;
        const targetRunId = backendRun?.run_id || savedRunId;
        setCaseId(
          backendRun?.case_id
          || loadedCases.find((item) => item.replayable)?.case_id
          || '',
        );
        if (targetRunId) {
          localStorage.setItem(STORAGE_KEY, targetRunId);
          const lastSeq = targetRunId === savedRunId
            ? Number(localStorage.getItem(`${STORAGE_KEY}:${targetRunId}:seq`) || 0)
            : 0;
          setRunId(targetRunId);
          await refreshRun(targetRunId, lastSeq);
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

  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/replay`;
    let ws;
    let closed = false;

    const connect = () => {
      if (closed) return;
      try {
        ws = new WebSocket(wsUrl);
        ws.onmessage = (msgEvent) => {
          try {
            const msg = JSON.parse(msgEvent.data);
            if (msg.type === 'replay_tick') {
              setRun((prev) => ({
                ...(prev || {}),
                run_id: msg.run_id,
                case_id: msg.case_id,
                status: msg.status,
                processed_readings: msg.processed_readings,
                total_readings: msg.total_readings,
                valid_readings: msg.valid_readings,
              }));
              setEvents((current) => {
                if (current.some((e) => e.seq === msg.seq && (!msg.run_id || e.run_id === msg.run_id))) {
                  return current;
                }
                return [
                  ...current,
                  {
                    run_id: msg.run_id,
                    seq: msg.seq,
                    event_type: 'REPLAY_TICK',
                    source_timestamp: msg.source_timestamp,
                    layer_source: 'LAYER1,LAYER2,LAYER3',
                    payload: msg.payload,
                  },
                ].sort((a, b) => a.seq - b.seq);
              });
            }
          } catch {
            // Ignore malformed WS payloads.
          }
        };
      } catch {
        // Fallback to REST polling.
      }
    };

    connect();
    return () => {
      closed = true;
      if (ws) ws.close();
    };
  }, []);

  const chartPoints = useMemo(() => {
    return events.slice(-120).map((event) => {
      const values = event.payload?.source_values || {};
      const layer2 = event.payload?.layer2 || {};
      const rawTs = event.source_timestamp || event.processed_at || '';
      const shortTime = rawTs ? rawTs.slice(5, 16).replace('T', ' ') : `#${event.seq}`;
      const ati = values.ATI != null ? Number(values.ATI) : null;
      const oti = values.OTI != null ? Number(values.OTI) : null;
      const diff =
        values.OTI_ATI_DIFF != null
          ? Number(values.OTI_ATI_DIFF)
          : oti != null && ati != null
            ? Number((oti - ati).toFixed(2))
            : null;
      return {
        seq: event.seq,
        time: shortTime,
        ambient: ati,
        tempDev: diff,
        current: values.CURRENT_AGG != null ? Number(values.CURRENT_AGG) : null,
        voltage: values.VOLTAGE_AGG != null ? Number(values.VOLTAGE_AGG) : null,
        score: layer2.overall_score != null ? Number(layer2.overall_score) : null,
        threshold: layer2.threshold != null ? Number(layer2.threshold) : null,
      };
    });
  }, [events]);

  const scoredPoints = useMemo(() => chartPoints.filter((p) => p.score != null), [chartPoints]);
  const activeThreshold = useMemo(() => {
    const lastWithThreshold = [...chartPoints].reverse().find((p) => p.threshold != null);
    return lastWithThreshold?.threshold ?? 1.2132;
  }, [chartPoints]);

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
      const started = await api.startReplay({
        case_id: caseId,
        device_id: 'T1',
        speed,
        replace_active: true,
      });
      localStorage.setItem(STORAGE_KEY, started.run_id);
      localStorage.setItem(`${STORAGE_KEY}:${started.run_id}:seq`, '0');
      replayCtx?.setActiveRun?.(started.run_id, caseId, started.total_readings || 0, 'T1');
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
    replayCtx?.clearActiveRun?.();
    setEvents([]);
    if (runId) localStorage.setItem(`${STORAGE_KEY}:${runId}:seq`, '0');
  };

  const isActive = ['RUNNING', 'PAUSED', 'STEPPING'].includes(run?.status);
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
                {item.source_type === 'USER_UPLOAD' && item.original_filename ? ` · ${item.original_filename}` : ''}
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
          <button type="button" onClick={() => perform(api.resumeReplay)} disabled={run?.status !== 'PAUSED' || working}
            className="rounded-lg border border-slate-700 p-2 disabled:opacity-40" aria-label="Resume replay"><Play size={16} /></button>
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

      {/* CSV telemetry upload → validated and registered as CASE-26 */}
      <details className="mt-4 rounded-xl border border-slate-800 bg-slate-950/60 p-4" open={!!uploadResult || !!uploadError}>
        <summary className="cursor-pointer text-sm font-semibold text-white">
          Upload 96-reading telemetry CSV
          <span className="ml-2 rounded-full border border-violet-400/30 px-2 py-0.5 text-[10px] font-normal text-violet-200">registers CASE-26</span>
        </summary>
        <p className="mt-2 text-xs text-slate-400">
          Required columns: DeviceTimeStamp, ATI, OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG.
          Exactly 96 rows (one full 96-step window), chronological ISO timestamps, uniform sampling interval.
          The dataset is validated by the backend and replayed through the unchanged Layer 1 → frozen Layer 2 → Layer 3 pipeline.
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={(event) => {
              setUploadFile(event.target.files?.[0] || null);
              setUploadResult(null);
              setUploadError('');
            }}
            disabled={uploading}
            className="block w-full max-w-sm rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-300 file:mr-3 file:rounded-md file:border-0 file:bg-violet-600 file:px-3 file:py-1.5 file:text-white"
          />
          <button
            type="button"
            onClick={handleUpload}
            disabled={!uploadFile || uploading}
            className="rounded-lg bg-violet-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40"
          >
            {uploading ? 'Validating…' : 'Upload & validate'}
          </button>
          {uploadFile && <span className="text-xs text-slate-400">{uploadFile.name}</span>}
        </div>
        {uploadError && (
          <div role="alert" className="mt-3 rounded-lg border border-red-500/40 bg-red-950/30 p-3 text-xs text-red-200">
            {uploadError}
          </div>
        )}
        {uploadResult && (
          <div className="mt-3 space-y-2 rounded-lg border border-emerald-500/30 bg-emerald-950/20 p-3 text-xs text-slate-300">
            <p className="font-semibold text-emerald-300">
              {uploadResult.case_id} registered — {uploadResult.reading_count} valid readings, {uploadResult.window_steps}-step window
            </p>
            <p>
              File: {uploadResult.original_filename} · Interval: {uploadResult.interval_s ?? 'n/a'} s ·
              Window: {uploadResult.first_timestamp} → {uploadResult.last_timestamp}
            </p>
            <p className="break-all text-slate-400">Checksum: {uploadResult.checksum_sha256}</p>
            <div className="overflow-x-auto">
              <table className="mt-1 text-[11px] text-slate-300">
                <thead>
                  <tr className="text-slate-500">
                    <th className="pr-3 text-left">Feature</th>
                    <th className="pr-3 text-right">Min</th>
                    <th className="text-right">Max</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(uploadResult.feature_summary || {}).map(([name, range]) => (
                    <tr key={name}>
                      <td className="pr-3">{name}</td>
                      <td className="pr-3 text-right tabular-nums">{range.min ?? '—'}</td>
                      <td className="text-right tabular-nums">{range.max ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-slate-400">
              {uploadResult.case_id} is now selectable above. Replays of this dataset run through the existing pipeline and their results are kept per run.
            </p>
          </div>
        )}
        {(() => {
          const uploadedCases = cases.filter((item) => item.source_type === 'USER_UPLOAD');
          if (!uploadedCases.length) return null;
          return (
            <div className="mt-3 rounded-lg border border-violet-400/25 bg-violet-950/20 p-3">
              <p className="text-xs font-semibold text-violet-200">
                Registered uploads ({uploadedCases.length}) — permanently kept, individually replayable
              </p>
              <table className="mt-2 w-full text-[11px] text-slate-300">
                <thead>
                  <tr className="text-slate-500">
                    <th className="pr-3 text-left">Case</th>
                    <th className="pr-3 text-left">Filename</th>
                    <th className="pr-3 text-right">Readings</th>
                    <th className="pr-3 text-left">Validation</th>
                    <th className="text-left">Last replay</th>
                  </tr>
                </thead>
                <tbody>
                  {uploadedCases.map((item) => (
                    <tr key={item.case_id}>
                      <td className="pr-3 font-semibold text-white">{item.case_id}</td>
                      <td className="pr-3 truncate max-w-[180px]" title={item.original_filename}>{item.original_filename}</td>
                      <td className="pr-3 text-right tabular-nums">{item.source_readings ?? item.reading_count ?? '—'}</td>
                      <td className="pr-3 text-emerald-300">{item.validation_status || 'VALID'}</td>
                      <td className="text-slate-400">{item.replay_status || 'NOT_RUN'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        })()}
      </details>

      {run && (
        <div className="mt-4">
          <div className="flex flex-wrap justify-between gap-2 text-xs text-slate-400">
            <span>{run.case_id} · {run.run_id} · {run.speed}</span>
            <span>{run.processed_readings || 0} / {run.total_readings || 0} readings · {run.valid_readings || 0} valid</span>
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-800">
            <div className="h-full bg-violet-500 transition-all" style={{ width: `${progress}%` }} />
          </div>
          {run.error_message && <p className="mt-2 text-xs text-red-300">{run.error_code ? `${run.error_code}: ` : ''}{run.error_message}</p>}
        </div>
      )}

      {/* 4 Live-Updating Replay Charts (always visible) */}
      <div className="mt-5 grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="mb-2 flex items-center justify-between">
              <h4 className="text-xs font-semibold text-white">Ambient Temperature &amp; Temperature Deviation (°C)</h4>
              <span className="text-[11px] text-slate-400">{chartPoints.length} pts</span>
            </div>
            <div className="h-48">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartPoints}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                  <XAxis dataKey="time" tick={{ fill: '#94a3b8', fontSize: 10 }} minTickGap={24} />
                  <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} width={36} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f0c14', border: '1px solid rgba(255,255,255,0.1)', fontSize: 11 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="ambient" name="Ambient (°C)" stroke="#f59e0b" dot={false} strokeWidth={2} isAnimationActive={false} />
                  <Line type="monotone" dataKey="tempDev" name="Temp Deviation (°C)" stroke="#2dd4bf" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="mb-2 flex items-center justify-between">
              <h4 className="text-xs font-semibold text-white">Load Current (A)</h4>
              <span className="text-[11px] text-slate-400">Warn 150 A · Rec 135 A</span>
            </div>
            <div className="h-48">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartPoints}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                  <XAxis dataKey="time" tick={{ fill: '#94a3b8', fontSize: 10 }} minTickGap={24} />
                  <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} width={36} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f0c14', border: '1px solid rgba(255,255,255,0.1)', fontSize: 11 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="current" name="Current (A)" stroke="#60a5fa" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="mb-2 flex items-center justify-between">
              <h4 className="text-xs font-semibold text-white">Line Voltage (V)</h4>
              <span className="text-[11px] text-slate-400">Band 220–260 V</span>
            </div>
            <div className="h-48">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartPoints}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                  <XAxis dataKey="time" tick={{ fill: '#94a3b8', fontSize: 10 }} minTickGap={24} />
                  <YAxis domain={['auto', 'auto']} tick={{ fill: '#94a3b8', fontSize: 10 }} width={36} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f0c14', border: '1px solid rgba(255,255,255,0.1)', fontSize: 11 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="voltage" name="Voltage (V)" stroke="#a78bfa" dot={false} strokeWidth={2} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="mb-2 flex items-center justify-between">
              <h4 className="text-xs font-semibold text-white">LSTM Autoencoder Reconstruction Error vs Frozen Threshold</h4>
              <span className="text-[11px] text-slate-400">Threshold {activeThreshold.toFixed(4)}</span>
            </div>
            <div className="h-48">
              {scoredPoints.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={scoredPoints}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="time" tick={{ fill: '#94a3b8', fontSize: 10 }} minTickGap={24} />
                    <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} width={40} />
                    <Tooltip contentStyle={{ backgroundColor: '#0f0c14', border: '1px solid rgba(255,255,255,0.1)', fontSize: 11 }} />
                    <ReferenceLine y={activeThreshold} stroke="#f87171" strokeDasharray="4 4" />
                    <Line type="monotone" dataKey="score" name="Reconstruction Error" stroke="#e879f9" dot={false} strokeWidth={2} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              ) : (
                <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-slate-700 px-4 text-center text-xs text-amber-300">
                  Collecting valid history: {Math.min(96, run?.valid_readings || 0)}/96 observations required for first AI window
                </div>
              )}
            </div>
          </div>
        </div>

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
