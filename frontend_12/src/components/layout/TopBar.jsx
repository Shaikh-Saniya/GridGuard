import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Bell, Menu } from 'lucide-react';
import { useSampleData } from '../../contexts/SampleDataContext';
import { api } from '../../services/apiClient';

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
  const { sampleMode, setSampleMode, alerts } = useSampleData();
  const [liveOpenAlertsCount, setLiveOpenAlertsCount] = useState(null);
  const openAlertsCount = sampleMode
    ? alerts.filter((a) => !a.acknowledged).length
    : liveOpenAlertsCount;

  useEffect(() => {
    if (sampleMode) return undefined;

    let active = true;
    api.getDashboardSummary()
      .then((summary) => {
        if (active) setLiveOpenAlertsCount(summary.active_alerts_count ?? null);
      })
      .catch((error) => {
        console.error('Unable to load the live alert count', error);
        if (active) setLiveOpenAlertsCount(null);
      });

    return () => { active = false; };
  }, [sampleMode]);

  return (
    <header className="gg-page-header flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
      <div className="flex items-start gap-3">
        {onMenuClick && (
          <button
            onClick={onMenuClick}
            className="mt-1 rounded-xl border border-pink-400/20 bg-pink-500/5 p-2 text-slate-300 hover:text-white md:hidden"
            aria-label="Open menu"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <div>
          <h1 className="gg-page-title">
            {titleWhite}
            {titleAccent && (
              <span className="text-pink-300"> {titleAccent}</span>
            )}
          </h1>
          {subtitle && (
            <p className="gg-page-subtitle">{subtitle}</p>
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
                ? 'border-pink-400/20 bg-pink-500/5 text-slate-300 hover:border-pink-400/40'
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
            className="relative flex h-9 w-9 cursor-pointer items-center justify-center rounded-full border border-pink-400/15 bg-pink-500/5 text-slate-300 transition-colors hover:border-pink-400/40 hover:text-white"
            title="View Alerts & Reports"
          >
            <Bell className="w-4 h-4 stroke-[1.75]" />
            {openAlertsCount > 0 && (
              <span className="absolute right-2 top-1.5 h-1.5 w-1.5 rounded-full bg-pink-400" />
            )}
          </button>
        )}
      </div>
    </header>
  );
}
