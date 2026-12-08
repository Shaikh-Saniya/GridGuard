import React from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import {
  Home,
  LayoutGrid,
  Activity,
  Globe,
  Thermometer,
  Cpu,
  Wrench,
  Bell,
  PlayCircle,
  Zap,
  ShieldCheck,
} from 'lucide-react';

const TX_NAV = [
  { to: '/', label: 'Home', icon: Home },
  { to: '/dashboard', label: 'Dashboard', icon: LayoutGrid },
  { to: '/monitoring', label: 'Live Monitoring', icon: Activity },
  { to: '/el-nino', label: 'El Niño Monitor', icon: Globe },
  { to: '/thermal-stress', label: 'Thermal Stress', icon: Thermometer },
  { to: '/anomaly', label: 'AI Anomaly Detection', icon: Cpu },
  { to: '/maintenance', label: 'Predictive Maintenance', icon: Wrench },
  { to: '/alerts', label: 'Alerts & Reports', icon: Bell },
  { to: '/replay', label: 'Transformer Replay', icon: PlayCircle },
];

const MOTOR_NAV = [
  { to: '/motor/monitor', label: 'Motor Monitor', icon: Zap },
  { to: '/motor/replay', label: 'Motor Replay', icon: PlayCircle },
];

export default function Layout({
  workspace,
  setWorkspace,
  transformerId,
  setTransformerId,
  motorSource,
  setMotorSource,
  children,
}) {
  const navigate = useNavigate();

  const switchWorkspace = (next) => {
    setWorkspace(next);
    navigate(next === 'motor' ? '/motor/monitor' : '/dashboard');
  };

  return (
    <div className="min-h-screen flex bg-[#0b090e] text-[#f3eef6]">
      <aside className="w-64 shrink-0 border-r border-white/8 bg-[#0e0b12] flex flex-col justify-between p-4">
        <div>
          <div className="flex items-center gap-2.5 px-2 py-3 mb-4">
            <div className="w-8 h-8 rounded-lg bg-[#d4b2d8]/15 border border-[#d4b2d8]/30 flex items-center justify-center">
              <ShieldCheck className="w-4 h-4 text-[#d4b2d8]" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight">GridGuard AI</div>
              <div className="text-[10px] text-[#9b8ea8]">PowerSentinel</div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-white/5 mb-4">
            <button
              onClick={() => switchWorkspace('transformer')}
              className={`py-1.5 text-xs font-medium rounded-lg transition cursor-pointer ${
                workspace === 'transformer'
                  ? 'bg-[#d4b2d8]/20 text-[#f3eef6] border border-[#d4b2d8]/30'
                  : 'text-[#9b8ea8] hover:text-white'
              }`}
            >
              Transformer
            </button>
            <button
              onClick={() => switchWorkspace('motor')}
              className={`py-1.5 text-xs font-medium rounded-lg transition cursor-pointer ${
                workspace === 'motor'
                  ? 'bg-[#d4b2d8]/20 text-[#f3eef6] border border-[#d4b2d8]/30'
                  : 'text-[#9b8ea8] hover:text-white'
              }`}
            >
              Motor
            </button>
          </div>

          {workspace === 'transformer' ? (
            <div className="mb-4 px-1">
              <label className="block text-[10px] uppercase tracking-wider text-[#9b8ea8] mb-1">
                Active Transformer
              </label>
              <select
                value={transformerId}
                onChange={(e) => setTransformerId(e.target.value)}
                className="w-full bg-[#17121d] border border-white/10 rounded-lg px-2.5 py-1.5 text-xs text-[#f3eef6]"
              >
                <option value="TX-101">TX-101</option>
                <option value="TX-102">TX-102</option>
              </select>
            </div>
          ) : (
            <div className="mb-4 px-1">
              <label className="block text-[10px] uppercase tracking-wider text-[#9b8ea8] mb-1">
                Motor Source (motor-A)
              </label>
              <select
                value={motorSource}
                onChange={(e) => setMotorSource(e.target.value)}
                className="w-full bg-[#17121d] border border-white/10 rounded-lg px-2.5 py-1.5 text-xs text-[#f3eef6]"
              >
                {['LIVE', 'DUMMY', 'RECORDED', 'SIMULATION', 'REPLAY'].map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
          )}

          <nav className="space-y-1">
            {(workspace === 'transformer' ? TX_NAV : MOTOR_NAV).map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === '/'}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition ${
                      isActive
                        ? 'bg-gradient-to-r from-[#d4b2d8]/20 to-transparent text-[#f3eef6] border border-[#d4b2d8]/25'
                        : 'text-[#9b8ea8] hover:text-[#f3eef6] hover:bg-white/5'
                    }`
                  }
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        <div className="px-2 pt-4 border-t border-white/8 text-[11px] text-[#9b8ea8]">
          Live FastAPI + WebSocket
        </div>
      </aside>

      <main className="flex-1 p-6 overflow-y-auto">{children}</main>
    </div>
  );
}
