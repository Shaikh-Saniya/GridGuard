import React, { useState } from 'react';
import { Bell, User, Menu, Zap, CheckCircle2 } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import { useTransformer } from '../../contexts/TransformerContext';
import { api } from '../../services/apiClient';

export default function Header({ title, subtitle, onMenuClick, showTransformerSelector = true }) {
  const { pathname } = useLocation();
  const isMotorWorkspace = pathname.startsWith('/motor') || pathname.startsWith('/monitor');
  const { selectedTransformer, setSelectedTransformer, transformers } = useTransformer();
  const [simulating, setSimulating] = useState(false);
  const [simSuccess, setSimSuccess] = useState(false);

  const handleSimulate = async () => {
    setSimulating(true);
    try {
      await api.triggerSimulateTick(selectedTransformer);
      setSimSuccess(true);
      setTimeout(() => setSimSuccess(false), 2500);
    } catch (e) {
      console.error('Simulation trigger failed:', e);
    } finally {
      setSimulating(false);
    }
  };

  return (
    <header className="gg-page-header flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
      <div className="flex items-center gap-3">
        <button
          onClick={onMenuClick}
          className="p-2 rounded-lg bg-slate-800/60 text-slate-300 md:hidden hover:bg-slate-800"
        >
          <Menu className="w-5 h-5" />
        </button>
        <div>
          <h2 className="gg-page-title">{title}</h2>
          {subtitle && <p className="gg-page-subtitle">{subtitle}</p>}
        </div>
      </div>

      <div className="flex items-center gap-3 self-end sm:self-auto">
        {!isMotorWorkspace && (
          <>
            {showTransformerSelector && (
              <select
                aria-label="Select transformer"
                value={selectedTransformer}
                onChange={(e) => setSelectedTransformer(e.target.value)}
                className="rounded-lg border border-pink-400/20 bg-black/40 px-3 py-1.5 text-xs font-medium text-slate-200 focus:border-pink-400 focus:outline-none"
              >
                {transformers.length > 0 ? (
                  transformers.map((tx) => (
                    <option key={tx.id} value={tx.transformer_code}>
                      {tx.transformer_code} - {tx.name}
                    </option>
                  ))
                ) : (
                  <option value="TX-101">TX-101 - Main Substation</option>
                )}
              </select>
            )}

            <button
              onClick={handleSimulate}
              disabled={simulating}
              className={`
                flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all duration-200
                ${simSuccess
                  ? 'border border-emerald-500/40 bg-emerald-500/20 text-emerald-400'
                  : 'border border-pink-400/25 bg-pink-500/10 text-pink-200 hover:bg-pink-500/20'}
              `}
              title="Trigger realistic dev telemetry stream"
            >
              {simSuccess ? (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Ingested ⚡</span>
                </>
              ) : (
                <>
                  <Zap className="w-3.5 h-3.5 text-pink-300" />
                  <span>Simulate Telemetry</span>
                </>
              )}
            </button>
          </>
        )}

        {/* Notifications */}
        <div className="relative cursor-pointer rounded-lg border border-pink-400/15 bg-black/30 p-2 text-slate-300 hover:text-white">
          <Bell className="w-4 h-4" />
          <span className="absolute right-1 top-1 h-2 w-2 animate-pulse rounded-full bg-pink-400"></span>
        </div>

        {/* User Profile */}
        <div className="flex h-8 w-8 items-center justify-center rounded-full border border-pink-400/20 bg-pink-500/10 text-pink-200">
          <User className="w-4 h-4" />
        </div>
      </div>
    </header>
  );
}
