import React, { useEffect, useState } from 'react';
import { Activity, Bell, Menu, Shield } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import { api } from '../../services/apiClient';
import { motorApi } from '../../features/motor/services/motorApi';

function workspaceFromPath(pathname) {
  return pathname.startsWith('/motor') || pathname.startsWith('/monitor')
    ? 'motor'
    : 'transformer';
}

export default function WorkspaceHeader({ onMenuClick }) {
  const location = useLocation();
  const navigate = useNavigate();
  const workspace = workspaceFromPath(location.pathname);
  const [connection, setConnection] = useState('CHECKING');

  useEffect(() => {
    let active = true;
    const statusRequest = workspace === 'motor'
      ? motorApi.getOverview()
      : api.getTransformerModelStatus();
    statusRequest
      .then(() => {
        if (active) setConnection('CONNECTED');
      })
      .catch(() => {
        if (active) setConnection('DISCONNECTED');
      });
    return () => { active = false; };
  }, [workspace]);

  const selectWorkspace = (nextWorkspace) => {
    if (nextWorkspace === workspace) return;
    navigate(nextWorkspace === 'motor' ? '/motor/dashboard' : '/transformer/dashboard');
  };

  return (
    <header className="sticky top-0 z-20 border-b border-pink-400/15 bg-[#0b070c]/90 px-4 py-3 backdrop-blur-xl sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <button onClick={onMenuClick} className="rounded-lg border border-pink-400/20 p-2 text-slate-300 md:hidden" aria-label="Open navigation">
            <Menu className="h-4 w-4" />
          </button>
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-pink-400/30 bg-gradient-to-br from-pink-500/25 to-fuchsia-900/20 text-pink-300 shadow-[0_0_20px_rgba(148,101,207,0.18)]">
            <Shield className="h-5 w-5" />
          </div>
          <div className="leading-tight">
            <p className="font-bold tracking-wide text-white">GridGuard <span className="text-pink-400">AI</span></p>
            <p className="hidden text-[10px] tracking-[0.16em] text-slate-500 sm:block">PREDICTIVE MAINTENANCE</p>
          </div>
        </div>

        <div className="flex items-center gap-2 sm:gap-4">
          <div className="flex rounded-xl border border-pink-400/20 bg-black/45 p-1" aria-label="Workspace">
            {['transformer', 'motor'].map((item) => (
              <button
                key={item}
                onClick={() => selectWorkspace(item)}
                aria-pressed={workspace === item}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold capitalize transition ${
                  workspace === item
                    ? 'bg-gradient-to-r from-pink-600 to-fuchsia-500 text-white shadow-[0_0_16px_rgba(148,101,207,0.25)]'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {item}
              </button>
            ))}
          </div>
          <div className="hidden items-center gap-2 text-[11px] text-slate-400 sm:flex">
            <Activity className={`h-3.5 w-3.5 ${connection === 'CONNECTED' ? 'text-emerald-400' : connection === 'DEGRADED' ? 'text-amber-400' : 'text-red-400'}`} />
            <span>{connection === 'CHECKING' ? 'Checking backend' : connection}</span>
          </div>
          <button className="relative rounded-lg border border-pink-400/15 bg-black/30 p-2 text-slate-300" aria-label="Notifications">
            <Bell className="h-4 w-4" />
          </button>
        </div>
      </div>
    </header>
  );
}
