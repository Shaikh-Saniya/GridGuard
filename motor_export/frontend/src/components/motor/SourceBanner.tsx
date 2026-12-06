import React from 'react';
import { Radio } from 'lucide-react';
import { useMotor } from '../../context/MotorContext';
import type { MotorSource } from '../../types/motor';
import { StatusBadge } from '../StatusBadge';

const SOURCES: MotorSource[] = ['LIVE', 'SIMULATION', 'REPLAY', 'RECORDED', 'DUMMY'];

export const MotorSourceBanner: React.FC<{ allowSwitch?: boolean }> = ({ allowSwitch = true }) => {
  const { source, setSource, overview, wsConnected, runtime } = useMotor();
  const effective = overview?.effective_status || (source === 'LIVE' ? 'OFFLINE' : source);
  const isLiveConnected = source === 'LIVE' && overview?.online;

  const tone =
    isLiveConnected
      ? 'bg-emerald-500/10 border-emerald-500/35 text-emerald-200'
      : source === 'LIVE'
        ? 'bg-slate-800/70 border-slate-600/50 text-slate-200'
        : source === 'REPLAY'
          ? 'bg-purple-500/10 border-purple-500/35 text-purple-200'
          : source === 'RECORDED'
            ? 'bg-blue-500/10 border-blue-500/35 text-blue-200'
            : 'bg-amber-500/10 border-amber-500/35 text-amber-200';

  const subtitle =
    source === 'LIVE'
      ? isLiveConnected
        ? 'Hardware ESP32 node online within heartbeat window'
        : runtime?.motor_state === 'SENSOR_ERROR'
          ? 'ESP32 offline or sensor fault active — NOT receiving valid LIVE stream'
          : 'No active ESP32 heartbeat within timeout — Device OFFLINE'
      : source === 'SIMULATION'
        ? 'SYNTHETIC SIMULATION STREAM — Not live physical equipment telemetry'
        : source === 'DUMMY'
          ? 'SYNTHETIC DUMMY / FAULT-INJECTION FEED — Not live equipment telemetry'
          : source === 'REPLAY'
            ? 'ISOLATED HISTORICAL REPLAY — Independent from LIVE motor state'
            : 'IMPORTED RECORDED CSV RUN — Historical dataset';

  return (
    <div className={`rounded-md border px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 ${tone}`}>
      <div className="flex items-center gap-2.5 text-[12px]">
        <Radio className={`w-4 h-4 ${isLiveConnected ? 'text-emerald-400 animate-pulse' : 'text-current opacity-80'}`} />
        <StatusBadge label={effective} />
        <span className="font-medium">{subtitle}</span>
        <span className="text-[11px] opacity-75">
          · WS {wsConnected ? 'Connected' : 'Polling'}
        </span>
      </div>

      {allowSwitch && (
        <div className="flex items-center gap-1.5 text-[11px]">
          <span className="opacity-75 mr-1">Source:</span>
          {SOURCES.map((s) => (
            <button
              key={s}
              onClick={() => setSource(s)}
              className={`px-2 py-1 rounded border cursor-pointer transition-colors ${
                source === s
                  ? 'bg-white/15 border-white/40 text-white font-semibold'
                  : 'bg-black/20 border-white/10 text-slate-300 hover:text-white'
              }`}
            >
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
