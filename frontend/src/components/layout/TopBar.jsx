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
    <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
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
    </header>
  );
}
