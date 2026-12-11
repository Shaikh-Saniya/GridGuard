import React from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  Bell,
  Cpu,
  FlaskConical,
  LayoutDashboard,
  Monitor,
  ShieldCheck,
  SlidersHorizontal,
  Thermometer,
  Wrench,
  X,
} from 'lucide-react';

const transformerItems = [
  { name: 'Dashboard', path: '/dashboard', icon: LayoutDashboard },
  { name: 'Live Monitoring', path: '/live-monitoring', icon: Activity },
  { name: 'Thermal & Climate', path: '/thermal-stress', icon: Thermometer },
  { name: 'AI Anomaly', path: '/ai-anomaly-detection', icon: Cpu },
  { name: 'Three-Layer Analysis', path: '/transformer/demo', icon: ShieldCheck },
  { name: 'Predictive Maintenance', path: '/predictive-maintenance', icon: Wrench },
  { name: 'Simulation & Replay', path: '/simulation', icon: FlaskConical },
  { name: 'Alerts & Reports', path: '/alerts-reports', icon: Bell },
];

const motorItems = [
  { name: 'Motor Dashboard', path: '/motor/dashboard', icon: LayoutDashboard },
  { name: 'Motor Monitor', path: '/motor/monitor', icon: Activity },
  { name: 'Health', path: '/motor/health', icon: ShieldCheck },
  { name: 'Motor Rules', path: '/motor/rules', icon: ShieldCheck },
  { name: 'Motor Alerts', path: '/motor/alerts', icon: Bell },
  { name: 'Motor Simulation', path: '/motor/simulation', icon: FlaskConical },
  { name: 'Motor Replay', path: '/motor/replay', icon: Activity },
  { name: 'Motor History', path: '/motor/history', icon: Monitor },
  { name: 'Devices & Sensors', path: '/motor/devices', icon: Monitor },
];

function NavigationLink({ item, onClose }) {
  const Icon = item.icon;
  return (
    <NavLink
      end
      to={item.path}
      onClick={onClose}
      className={({ isActive }) => `
        flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-[13px] transition-all duration-150
        ${isActive
          ? 'gg-nav-active font-medium text-white'
          : 'text-[#9B95A6] hover:bg-white/[0.04] hover:text-white'}
      `}
    >
      <Icon className="h-4 w-4 shrink-0 stroke-[1.75]" />
      <span className="truncate">{item.name}</span>
    </NavLink>
  );
}

export default function Sidebar({ isOpen, onClose }) {
  const location = useLocation();
  const navigate = useNavigate();
  const isMotor = location.pathname.startsWith('/motor') || location.pathname.startsWith('/monitor');
  const items = isMotor ? motorItems : transformerItems;

  return (
    <aside
      className={`
        fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-white/[0.06]
        bg-[#040306] transition-transform duration-300 md:translate-x-0
        ${isMotor ? 'sidebar-motor' : 'sidebar-transformer'}
        ${isOpen ? 'translate-x-0' : '-translate-x-full'}
      `}
    >
      <div className="flex items-center justify-between border-b border-white/[0.07] px-5 py-5">
        <button
          type="button"
          onClick={() => navigate('/dashboard')}
          className="group flex items-center gap-2.5 text-left"
          aria-label="GridGuard AI dashboard"
        >
          <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-violet-300/20 bg-violet-400/10 text-violet-200 transition-colors group-hover:bg-violet-400/20">
            <ShieldCheck className="h-4 w-4" />
          </span>
          <span className="text-[15px] font-semibold tracking-tight text-white">GridGuard AI</span>
        </button>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-1.5 text-zinc-400 hover:text-white md:hidden"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="px-4 pt-5">
        <p className="px-1 pb-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
          Workspace
        </p>
        <div className="grid grid-cols-2 gap-1 rounded-xl border border-white/[0.08] bg-black/30 p-1">
          <button
            type="button"
            onClick={() => navigate('/dashboard')}
            aria-pressed={!isMotor}
            className={`rounded-lg px-2 py-2 text-xs font-medium transition ${
              !isMotor ? 'bg-violet-400/20 text-violet-100' : 'text-slate-400 hover:text-white'
            }`}
          >
            Transformer
          </button>
          <button
            type="button"
            onClick={() => navigate('/motor/monitor')}
            aria-pressed={isMotor}
            className={`rounded-lg px-2 py-2 text-xs font-medium transition ${
              isMotor ? 'bg-violet-400/20 text-violet-100' : 'text-slate-400 hover:text-white'
            }`}
          >
            Motor
          </button>
        </div>
      </div>

      <nav aria-label={`${isMotor ? 'Motor' : 'Transformer'} navigation`} className="mt-4 flex-1 space-y-1 overflow-y-auto px-3.5">
        {items.map((item) => <NavigationLink key={item.path} item={item} onClose={onClose} />)}
      </nav>

      <div className="border-t border-white/[0.07] px-3.5 py-4">
        <NavigationLink item={{ name: 'Settings', path: '/settings', icon: SlidersHorizontal }} onClose={onClose} />
      </div>
    </aside>
  );
}
