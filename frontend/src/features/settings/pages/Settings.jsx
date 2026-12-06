import React from 'react';
import { useNavigate } from 'react-router-dom';
import TopBar from '../../../components/layout/TopBar';
import { useSampleData } from '../../../contexts/SampleDataContext';

export default function Settings({ onMenuClick }) {
  const navigate = useNavigate();
  const { sampleMode, setSampleMode, assets } = useSampleData();

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="System"
        titleAccent="Settings"
        subtitle="Data source mode, monitored assets, and model thresholds"
        onMenuClick={onMenuClick}
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="gg-card-glow-plum p-5 space-y-4">
          <h3 className="text-[14.5px] font-medium text-white">Telemetry data mode</h3>
          <p className="text-[12.5px] text-[#8E8999] leading-relaxed">
            Use Sample data for instant offline exploration matching the dataset baseline, or switch to Live API to query the FastAPI backend on port 8000.
          </p>
          <div className="flex items-center gap-3">
            <button
              onClick={() => setSampleMode(true)}
              className={`px-4 py-2 rounded-full text-[12.5px] font-medium cursor-pointer ${
                sampleMode ? 'gg-pill-active-soft' : 'gg-pill-outline'
              }`}
            >
              Sample data
            </button>
            <button
              onClick={() => setSampleMode(false)}
              className={`px-4 py-2 rounded-full text-[12.5px] font-medium cursor-pointer ${
                !sampleMode ? 'gg-pill-active-soft' : 'gg-pill-outline'
              }`}
            >
              Live backend API
            </button>
          </div>
        </div>

        <div className="gg-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-[14.5px] font-medium text-white">Monitored assets</h3>
            <button
              onClick={() => navigate('/monitor/rules')}
              className="text-[12px] text-[#C8A6DC] hover:underline cursor-pointer"
            >
              View Motor Rules R1–R7
            </button>
          </div>
          <div className="divide-y divide-white/[0.06] text-[12.5px]">
            {sampleMode ? assets.map((a) => (
              <div key={a.id} className="py-2.5 flex items-center justify-between">
                <div>
                  <span className="text-white font-medium">{a.id}</span>
                  <span className="text-[#8E8999]"> · {a.subtitle}</span>
                </div>
                <span className={a.status === 'Critical' ? 'text-[#E5808A]' : 'text-[#6FCF97]'}>
                  {a.status}
                </span>
              </div>
            )) : (
              <p className="py-3 text-[#8E8999]">
                Live asset status is shown in the connected Transformer and Motor workspaces.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
