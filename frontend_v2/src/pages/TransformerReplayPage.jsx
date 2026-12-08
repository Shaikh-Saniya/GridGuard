import React, { useEffect, useState, useRef } from 'react';
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine } from 'recharts';
import { api } from '../services/api';
import { createWsUrl } from '../services/ws';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function TransformerReplayPage() {
  const [cases, setCases] = useState([]);
  const [selectedCase, setSelectedCase] = useState('');
  const [speed, setSpeed] = useState('1x');
  const [runId, setRunId] = useState(null);
  const [status, setStatus] = useState('IDLE');
  const [ticks, setTicks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);
  const wsRef = useRef(null);
  const lastSeqRef = useRef(0);

  useEffect(() => {
    api.getReplayCases()
      .then((d) => {
        const list = d.cases || [];
        setCases(list);
        if (list.length > 0) setSelectedCase(list[0].case_id);
      })
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const ws = new WebSocket(createWsUrl('/ws/replay'));
    wsRef.current = ws;
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'replay_tick' && msg.payload) {
          const sv = msg.payload.source_values || {};
          const l2 = msg.payload.layer2 || {};
          if (msg.seq != null && msg.seq > lastSeqRef.current) lastSeqRef.current = msg.seq;
          setTicks((prev) => [
            ...prev.slice(-199),
            {
              seq: msg.seq,
              ATI: sv.ATI,
              OTI_ATI_DIFF: sv.OTI_ATI_DIFF,
              CURRENT_AGG: sv.CURRENT_AGG,
              VOLTAGE_AGG: sv.VOLTAGE_AGG,
              overall_score: l2.overall_score,
              threshold: l2.threshold,
            },
          ]);
        }
      } catch {
        // ignore
      }
    };
    return () => ws.close();
  }, []);

  useEffect(() => {
    if (!runId) return undefined;
    const timer = setInterval(async () => {
      try {
        const st = await api.getReplayStatus(runId);
        if (st?.status) setStatus(st.status);
        const ev = await api.getReplayEvents(runId, lastSeqRef.current);
        const list = ev?.events || [];
        if (list.length > 0) {
          setTicks((prev) => {
            const seen = new Set(prev.map((p) => p.seq));
            const next = [...prev];
            for (const item of list) {
              const p = item.payload || {};
              const seq = item.seq ?? p.seq;
              if (seq == null || seen.has(seq)) continue;
              seen.add(seq);
              if (seq > lastSeqRef.current) lastSeqRef.current = seq;
              const sv = p.source_values || {};
              const l2 = p.layer2 || {};
              next.push({
                seq,
                ATI: sv.ATI,
                OTI_ATI_DIFF: sv.OTI_ATI_DIFF,
                CURRENT_AGG: sv.CURRENT_AGG,
                VOLTAGE_AGG: sv.VOLTAGE_AGG,
                overall_score: l2.overall_score,
                threshold: l2.threshold,
              });
            }
            return next.slice(-200);
          });
        }
      } catch {
        // WS or backend polling transient error
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [runId]);

  const handleStart = async () => {
    setErr(null);
    lastSeqRef.current = 0;
    setTicks([]);
    try {
      const res = await api.startReplay(selectedCase, 'T1', speed);
      setRunId(res.run_id);
      setStatus(res.status);
    } catch (e) {
      setErr(e.message);
    }
  };

  const handleControl = async (fn) => {
    if (!runId) return;
    try {
      const res = await fn(runId);
      if (res?.status) setStatus(res.status);
    } catch (e) {
      setErr(e.message);
    }
  };

  if (loading) return <LoadingState />;

  const latest = ticks[ticks.length - 1] || {};
  const validCount = Math.min(96, ticks.length);

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">Transformer Replay</h1>
        <p className="text-xs text-[#9b8ea8]">25-Case Production Replay (Layer 1 + Frozen Layer 2 + Layer 3)</p>
      </div>

      {err && <ErrorState message={err} />}

      <div className="gg-card p-4 flex flex-wrap items-center gap-3">
        <select
          value={selectedCase}
          onChange={(e) => setSelectedCase(e.target.value)}
          className="bg-[#17121d] border border-white/10 rounded-lg px-3 py-1.5 text-xs"
        >
          {cases.map((c) => (
            <option key={c.case_id} value={c.case_id}>{c.case_id}</option>
          ))}
        </select>

        <select
          value={speed}
          onChange={(e) => {
            setSpeed(e.target.value);
            if (runId) api.setReplaySpeed(runId, e.target.value).catch((e2) => setErr(e2.message));
          }}
          className="bg-[#17121d] border border-white/10 rounded-lg px-3 py-1.5 text-xs"
        >
          {['0.5x', '1x', '2x', '5x', 'fast'].map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>

        <button onClick={handleStart} className="px-3 py-1.5 rounded-lg bg-[#d4b2d8] text-[#140e1a] text-xs font-semibold cursor-pointer">Start</button>
        <button onClick={() => handleControl(api.pauseReplay)} className="px-3 py-1.5 rounded-lg bg-white/10 text-xs cursor-pointer">Pause</button>
        <button onClick={() => handleControl(api.resumeReplay)} className="px-3 py-1.5 rounded-lg bg-white/10 text-xs cursor-pointer">Resume</button>
        <button onClick={() => handleControl(api.stepReplay)} className="px-3 py-1.5 rounded-lg bg-white/10 text-xs cursor-pointer">Step</button>
        <button onClick={() => handleControl(api.stopReplay)} className="px-3 py-1.5 rounded-lg bg-rose-500/20 text-rose-200 text-xs cursor-pointer">Stop</button>
        <button onClick={() => handleControl(api.resetReplay)} className="px-3 py-1.5 rounded-lg bg-white/10 text-xs cursor-pointer">Reset</button>

        <span className="ml-auto text-xs text-[#b8adc2]">Status: <strong className="text-[#d4b2d8]">{status}</strong></span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="gg-card p-4">
          <div className="text-xs font-medium mb-2">1. Ambient Temp &amp; Temp Deviation (°C)</div>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={ticks}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="seq" stroke="#9b8ea8" fontSize={10} />
                <YAxis stroke="#9b8ea8" fontSize={10} />
                <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
                <Line type="monotone" dataKey="ATI" stroke="#d4b2d8" dot={false} />
                <Line type="monotone" dataKey="OTI_ATI_DIFF" stroke="#fbbf24" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="gg-card p-4">
          <div className="text-xs font-medium mb-2">2. Load Current (A)</div>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={ticks}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="seq" stroke="#9b8ea8" fontSize={10} />
                <YAxis stroke="#9b8ea8" fontSize={10} />
                <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
                <Line type="monotone" dataKey="CURRENT_AGG" stroke="#34d399" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="gg-card p-4">
          <div className="text-xs font-medium mb-2">3. Line Voltage (V)</div>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={ticks}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="seq" stroke="#9b8ea8" fontSize={10} />
                <YAxis stroke="#9b8ea8" fontSize={10} />
                <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
                <Line type="monotone" dataKey="VOLTAGE_AGG" stroke="#60a5fa" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="gg-card p-4">
          <div className="flex justify-between items-center mb-2">
            <span className="text-xs font-medium">4. LSTM Reconstruction Error vs Threshold</span>
            {latest.overall_score == null && (
              <span className="text-[11px] text-amber-300">Collecting valid history: {validCount}/96 observations</span>
            )}
          </div>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={ticks}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="seq" stroke="#9b8ea8" fontSize={10} />
                <YAxis stroke="#9b8ea8" fontSize={10} />
                <Tooltip contentStyle={{ backgroundColor: '#17121d', borderColor: 'rgba(255,255,255,0.1)' }} />
                {latest.threshold != null && <ReferenceLine y={latest.threshold} stroke="#f43f5e" strokeDasharray="4 4" />}
                <Line type="monotone" dataKey="overall_score" stroke="#f43f5e" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
