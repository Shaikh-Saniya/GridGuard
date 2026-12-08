import React from 'react';
import { AlertTriangle, Loader2 } from 'lucide-react';

export function LoadingState({ label = 'Loading live telemetry...' }) {
  return (
    <div className="gg-card p-8 flex items-center justify-center gap-3 text-[#b8adc2]">
      <Loader2 className="w-5 h-5 animate-spin text-[#d4b2d8]" />
      <span className="text-sm">{label}</span>
    </div>
  );
}

export function ErrorState({ message, onRetry }) {
  return (
    <div className="gg-card p-6 border-rose-500/30 bg-rose-950/20 flex items-center justify-between gap-4">
      <div className="flex items-center gap-3 text-rose-200">
        <AlertTriangle className="w-5 h-5 text-rose-400 shrink-0" />
        <div>
          <p className="text-sm font-medium">Backend Unavailable / API Error</p>
          <p className="text-xs text-rose-300/80 mt-0.5">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 text-xs font-medium cursor-pointer"
        >
          Retry
        </button>
      )}
    </div>
  );
}
