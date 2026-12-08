import React, { useEffect, useState } from 'react';
import { api } from '../services/api';
import { LoadingState, ErrorState } from '../components/StatusViews';

export default function MotorReplayPage({ motorSource }) {
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);
  const [replayRes, setReplayRes] = useState(null);

  useEffect(() => {
    setLoading(true);
    api.getMotorRuns('motor-A', motorSource === 'REPLAY' ? '' : motorSource)
      .then((d) => setRuns(Array.isArray(d) ? d : d?.runs || []))
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [motorSource]);

  const handleReplay = async (runId) => {
    setErr(null);
    try {
      const res = await api.startMotorReplay(runId, 1.0);
      setReplayRes(res);
    } catch (e) {
      setErr(e.message);
    }
  };

  if (loading) return <LoadingState />;
  if (err) return <ErrorState message={err} />;

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-2xl font-semibold text-[#d4b2d8]">Motor Replay</h1>
        <p className="text-xs text-[#9b8ea8]">Replay recorded/simulated motor runs</p>
      </div>

      {replayRes && (
        <div className="gg-card p-4 text-xs text-emerald-300">
          Started replay_run_id: <strong>{replayRes.replay_run_id}</strong> (status: {replayRes.status})
        </div>
      )}

      <div className="gg-card p-5 space-y-2">
        {runs.map((r) => (
          <div key={r.run_id} className="p-3 rounded-xl bg-white/4 flex items-center justify-between text-xs">
            <span>{r.run_id} · {r.source} · {r.status}</span>
            <button
              onClick={() => handleReplay(r.run_id)}
              className="px-3 py-1 rounded-lg bg-[#d4b2d8] text-[#140e1a] font-semibold cursor-pointer"
            >
              Replay 1x
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
