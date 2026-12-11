import React from 'react';
import { AlertTriangle, ShieldAlert } from 'lucide-react';
import { useTransformerStatus } from '../context/TransformerStatusContext';

/**
 * Transformer-only anomaly visual frame.
 *
 * Wraps the content of a Transformer page and, only when the authoritative
 * backend detection status is ANOMALY or CRITICAL, renders a prominent red
 * banner and a red treatment on the page container. Motor pages never use
 * this component, and the styling is scoped to .anomaly-frame-* classes so
 * no global theme changes occur.
 */
export default function TransformerAnomalyFrame({ children }) {
  const status = useTransformerStatus();

  if (!status.anomalyActive) {
    return <>{children}</>;
  }

  const critical = status.mode === 'CRITICAL';
  return (
    <div className={`anomaly-frame ${critical ? 'anomaly-frame-critical' : 'anomaly-frame-anomaly'}`}>
      <div
        role="alert"
        className={`anomaly-banner flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3 text-sm ${
          critical
            ? 'border-red-500/60 bg-red-950/50 text-red-100'
            : 'border-red-400/40 bg-red-950/30 text-red-100'
        }`}
      >
        {critical
          ? <ShieldAlert className="h-5 w-5 shrink-0 text-red-400" aria-hidden="true" />
          : <AlertTriangle className="h-5 w-5 shrink-0 text-red-400" aria-hidden="true" />}
        <div className="min-w-0 flex-1">
          <p className="font-semibold text-white">
            Transformer {critical ? 'CRITICAL anomaly' : 'anomaly detected'}
            <span className="ml-2 rounded-full border border-red-400/40 bg-red-500/20 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-red-100">
              {status.mode}
            </span>
            {status.source && (
              <span
                className={`ml-2 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                  status.source === 'REPLAY'
                    ? 'border border-violet-400/30 bg-violet-500/10 text-violet-200'
                    : 'border border-white/20 bg-white/5 text-slate-200'
                }`}
              >
                {status.source}
              </span>
            )}
          </p>
          {status.detail && <p className="mt-0.5 text-xs text-red-200/90">{status.detail}</p>}
        </div>
      </div>
      <div className="anomaly-frame-body">{children}</div>
    </div>
  );
}
