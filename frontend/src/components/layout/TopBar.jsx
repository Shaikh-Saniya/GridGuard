import React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Bell, Menu, Square } from 'lucide-react';
import { useActiveReplay } from '../../context/ActiveReplayContext';
import { useSampleData } from '../../context/SampleDataContext';

export default function TopBar({
  titleWhite,
  titleAccent,
  subtitle,
  onMenuClick,
  showSampleToggle = true,
  showBell = false,
  rightContent = null,
}) {
  const navigate = useNavigate();
  const location = useLocation();
  const { sampleMode, setSampleMode, alerts } = useSampleData();
  const replay = useActiveReplay();
  const openAlertsCount = alerts.filter((a) => !a.acknowledged).length;
  const transformerRoutes = [
    '/dashboard',
    '/live-monitoring',
    '/thermal-stress',
    '/el-nino-monitor',
    '/ai-anomaly-detection',
    '/predictive-maintenance',
    '/simulation',
    '/alerts-reports',
  ];
  const showTransformerReplay = location.pathname.startsWith('/transformer')
    || transformerRoutes.includes(location.pathname);

  return (
    <header className="space-y-3 mb-6">
      {showTransformerReplay && replay?.activeRunId && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-violet-400/35 bg-violet-500/15 px-4 py-2 text-xs text-violet-100">
          <span>
            Replay: <strong>{replay.activeCaseId}</strong> — {replay.currentIndex}/{replay.totalReadings}
            {['COMPLETED', 'STOPPED', 'FAILED', 'FAILED(worker_lost)'].includes(String(replay.status || '').toUpperCase()) && (
              <span className="ml-2 text-violet-300/80">last completed results retained</span>
            )}
          </span>
          {!['COMPLETED', 'STOPPED', 'FAILED', 'FAILED(worker_lost)'].includes(String(replay.status || '').toUpperCase()) && (
            <button
              type="button"
              onClick={() => replay.stopActiveRun()}
              className="inline-flex items-center gap-1.5 rounded-full border border-red-400/40 bg-red-500/20 px-3 py-1 text-[11px] font-medium text-red-200 hover:bg-red-500/30 cursor-pointer"
            >
              <Square className="h-3 w-3" /> Stop
            </button>
          )}
        </div>
      )}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div className="flex items-start gap-3">
        {onMenuClick && (
          <button
            onClick={onMenuClick}
            className="mt-1 p-2 rounded-xl bg-white/[0.04] border border-white/10 text-zinc-300 md:hidden hover:text-white"
            aria-label="Open menu"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div>
          <h1 className="text-[26px] sm:text-[28px] font-normal tracking-tight text-white leading-tight">
            {titleWhite}
            {titleAccent && (
              <span className="text-[#C8A6DC]"> {titleAccent}</span>
            )}
          </h1>
          {subtitle && (
            <p className="text-[12.5px] text-[#8E8999] mt-1">{subtitle}</p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2.5 self-start sm:self-center">
        {rightContent}

        {showSampleToggle && (
          <button
            onClick={() => setSampleMode(!sampleMode)}
            className={`px-3.5 py-1.5 rounded-full text-[12px] font-medium border transition-all cursor-pointer ${
              sampleMode
                ? 'bg-white/[0.04] border-white/15 text-[#D8D3E0] hover:border-[#C8A6DC]/40'
                : 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300'
            }`}
            title="Toggle between Sample dataset and Live backend API"
          >
            {sampleMode ? 'Sample data' : 'Live API'}
          </button>
        )}

        {showBell && (
          <button
            onClick={() => navigate('/alerts-reports')}
            className="relative w-9 h-9 rounded-full bg-white/[0.03] border border-white/12 flex items-center justify-center text-[#D8D3E0] hover:text-white hover:border-[#C8A6DC]/40 transition-colors cursor-pointer"
            title="View Alerts & Reports"
          >
            <Bell className="w-4 h-4 stroke-[1.75]" />
            {openAlertsCount > 0 && (
              <span className="absolute top-1.5 right-2 w-1.5 h-1.5 rounded-full bg-[#E5808A]" />
            )}
          </button>
        )}
      </div>
      </div>
    </header>
  );
}
