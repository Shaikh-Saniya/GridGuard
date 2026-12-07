import React from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { 
  Home, 
  LayoutDashboard, 
  Activity, 
  Globe, 
  Thermometer, 
  Cpu, 
  Wrench, 
  FlaskConical,
  BellRing,
  LogOut,
  Shield,
  Zap,
  Cog,
  Monitor,
  SlidersHorizontal,
  Network,
  Database,
} from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';

const navItems = [
  { name: 'Dashboard', path: '/transformer/dashboard', icon: LayoutDashboard, workspace: 'transformer' },
  { name: 'Asset Information', path: '/transformer/asset-information', icon: Monitor, workspace: 'transformer' },
  { name: 'Live Monitoring', path: '/transformer/live-monitoring', icon: Activity, workspace: 'transformer' },
  { name: 'Thermal & Climate', path: '/transformer/thermal-climate', icon: Thermometer, workspace: 'transformer' },
  { name: 'AI Anomaly', path: '/transformer/ai-anomaly', icon: Cpu, workspace: 'transformer' },
  { name: 'Three-Layer Analysis', path: '/transformer/demo', icon: Network, workspace: 'transformer' },
  { name: 'Predictive Maintenance', path: '/transformer/predictive-health', icon: Wrench, workspace: 'transformer' },
  { name: 'Simulation & Replay', path: '/transformer/simulation', icon: FlaskConical, workspace: 'transformer' },
  { name: 'Alerts & Reports', path: '/transformer/alerts', icon: BellRing, workspace: 'transformer' },
  { name: 'Devices & Sensors', path: '/transformer/devices', icon: Database, workspace: 'transformer' },
  { name: 'Dashboard', path: '/motor/dashboard', icon: LayoutDashboard, workspace: 'motor' },
  { name: 'Live Monitoring', path: '/motor/live', icon: Activity, workspace: 'motor' },
  { name: 'Health', path: '/motor/health', icon: Shield, workspace: 'motor' },
  { name: 'Motor Rules', path: '/motor/rules', icon: Zap, workspace: 'motor' },
  { name: 'Alerts', path: '/motor/alerts', icon: BellRing, workspace: 'motor' },
  { name: 'Simulation', path: '/motor/simulation', icon: FlaskConical, workspace: 'motor' },
  { name: 'Replay', path: '/motor/replay', icon: Activity, workspace: 'motor' },
  { name: 'History', path: '/motor/history', icon: Database, workspace: 'motor' },
  { name: 'Devices', path: '/motor/devices', icon: Monitor, workspace: 'motor' },
  { name: 'Settings', path: '/settings', icon: SlidersHorizontal, workspace: 'shared' },
];

export default function Sidebar({ isOpen, onClose }) {
  const { user, logout } = useAuth();
  const location = useLocation();
  const workspace = location.pathname.startsWith('/motor') || location.pathname.startsWith('/monitor')
    ? 'motor'
    : 'transformer';
  const visibleNav = navItems.filter((item) => item.workspace === workspace || item.workspace === 'shared');

  return (
    <aside className={`
      fixed top-0 left-0 bottom-0 z-40 flex w-64 flex-col justify-between overflow-hidden border-r border-pink-400/15 bg-[#0b070c]
      transition-transform duration-300 md:translate-x-0
      ${isOpen ? 'translate-x-0' : '-translate-x-full'}
    `}>
      {/* Brand Header */}
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="flex items-center gap-3 px-6 py-5 border-b border-slate-800/60">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-pink-600 via-fuchsia-600 to-rose-900 flex items-center justify-center shadow-lg shadow-pink-900/30">
            <Shield className="w-5 h-5 text-white stroke-[2.5]" />
          </div>
          <div>
            <h1 className="font-bold text-lg text-white tracking-wide flex items-center gap-1">
              GridGuard               <span className="text-pink-400">AI</span>
            </h1>
            <p className="text-[10px] text-slate-400 font-medium tracking-tight">POWER GRID INFRASTRUCTURE</p>
          </div>
        </div>

        {/* Navigation Order */}
        <nav className="mt-4 space-y-1.5 px-3 pb-4">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.path}
                to={item.path}
                onClick={onClose}
                className={({ isActive }) => `
                  flex items-center gap-3.5 px-3.5 py-3 rounded-lg text-sm font-medium transition-all duration-200
                  ${isActive 
                    ? 'nav-active text-pink-200 font-semibold'
                    : 'text-slate-400 hover:bg-pink-500/5 hover:text-slate-200'}
                `}
              >
                <Icon className="w-4 h-4 stroke-[2]" />
                <span>{item.name}</span>
              </NavLink>
            );
          })}
        </nav>
      </div>

      {/* User / Logout Footer */}
      <div className="shrink-0 border-t border-pink-400/15 p-4">
        <button
          onClick={logout}
          className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium text-slate-400 hover:text-red-400 hover:bg-red-500/10 transition-colors"
        >
          <LogOut className="w-4 h-4" />
          <span>Logout</span>
        </button>
      </div>
    </aside>
  );
}
