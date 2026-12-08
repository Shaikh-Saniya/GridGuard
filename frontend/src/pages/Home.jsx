import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, ShieldCheck, Activity, Cpu, Wrench } from 'lucide-react';
import { useSampleData } from '../context/SampleDataContext';
import { api } from '../services/api';
import { motorApi } from '../services/motor_api';

export default function Home() {
  const navigate = useNavigate();
  const { sampleMode, assets, alerts } = useSampleData();
  const [liveAssetCount, setLiveAssetCount] = useState(null);
  const [liveOpenAlerts, setLiveOpenAlerts] = useState(null);

  useEffect(() => {
    if (sampleMode) return;
    let active = true;
    Promise.all([
      api.getTransformerAssets().catch(() => null),
      motorApi.getDevices().catch(() => null),
      api.getAlerts(undefined, false).catch(() => null),
    ]).then(([txRes, motorRes, alertsRes]) => {
      if (!active) return;
      const txCount = Array.isArray(txRes?.assets) ? txRes.assets.length : 0;
      const motorCount = Array.isArray(motorRes) ? motorRes.length : 0;
      if (txRes || motorRes) setLiveAssetCount(txCount + motorCount);
      if (Array.isArray(alertsRes)) setLiveOpenAlerts(alertsRes.length);
    });
    return () => { active = false; };
  }, [sampleMode]);

  const assetCount = sampleMode ? assets.length : (liveAssetCount ?? 0);
  const openAlerts = sampleMode ? alerts.filter((a) => !a.acknowledged).length : (liveOpenAlerts ?? 0);

  return (
    <div className="min-h-screen bg-[#09070B] text-[#F3F0F7] flex flex-col justify-between p-6 sm:p-10 relative overflow-hidden">
      {/* Ambient plum glow */}
      <div className="absolute -top-32 left-1/2 -translate-x-1/2 w-[540px] h-[360px] bg-[#C8A6DC]/15 rounded-full blur-[120px] pointer-events-none" />

      <header className="flex items-center justify-between z-10 max-w-6xl w-full mx-auto">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-white/[0.06] border border-white/15 flex items-center justify-center text-white">
            <ShieldCheck className="w-4 h-4" />
          </div>
          <span className="font-semibold text-[16px] text-white tracking-tight">GridGuard AI</span>
        </div>

        <button
          onClick={() => navigate('/dashboard')}
          className="px-4 py-1.5 rounded-full text-[12.5px] gg-pill-outline cursor-pointer"
        >
          Open Console
        </button>
      </header>

      <main className="my-12 z-10 max-w-6xl w-full mx-auto space-y-12">
        <div className="space-y-6 max-w-3xl">
          <span className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full bg-white/[0.04] border border-white/12 text-[#C8A6DC] text-[12px]">
            Predictive Grid & Motor Intelligence
          </span>

          <h1 className="text-3xl sm:text-5xl font-normal tracking-tight text-white leading-[1.15]">
            AI Predictive Maintenance under{' '}
            <span className="text-[#C8A6DC]">El Niño Thermal Stress</span>
          </h1>

          <p className="text-[14.5px] text-[#8E8999] leading-relaxed max-w-2xl">
            Monitor high-voltage substation transformers and ESP32-instrumented motors with interactive Three.js 3D digital twins, LSTM autoencoder anomaly detection, and actionable inspection plans.
          </p>

          <div className="flex flex-wrap gap-3 pt-1">
            <button
              onClick={() => navigate('/dashboard')}
              className="inline-flex items-center gap-2.5 px-6 py-3 rounded-full text-[13px] gg-btn-primary cursor-pointer"
            >
              <span>Go to Dashboard</span>
              <ArrowRight className="w-4 h-4" />
            </button>
            <button
              onClick={() => navigate('/live-monitoring')}
              className="inline-flex items-center gap-2 px-6 py-3 rounded-full text-[13px] gg-pill-outline cursor-pointer"
            >
              <span>Explore 3D Digital Twins</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="gg-card-glow-plum p-6 space-y-3">
            <div className="w-10 h-10 rounded-xl bg-[#C8A6DC]/12 border border-[#C8A6DC]/25 text-[#C8A6DC] flex items-center justify-center">
              <Activity className="w-5 h-5" />
            </div>
            <h3 className="text-[15px] font-medium text-white">3D Digital Twins</h3>
            <p className="text-[12.5px] text-[#8E8999] leading-relaxed">
              Interactive Three.js transformer & induction motor models with thermal heatmaps, X-Ray cutaway, and exploded inspection.
            </p>
          </div>

          <div className="gg-card p-6 space-y-3">
            <div className="w-10 h-10 rounded-xl bg-[#6FCF97]/12 border border-[#6FCF97]/25 text-[#6FCF97] flex items-center justify-center">
              <Cpu className="w-5 h-5" />
            </div>
            <h3 className="text-[15px] font-medium text-white">LSTM Anomaly Detection</h3>
            <p className="text-[12.5px] text-[#8E8999] leading-relaxed">
              96-step sequence reconstruction error analysis pinpointing temperature deviation, current, and voltage drift.
            </p>
          </div>

          <div className="gg-card p-6 space-y-3">
            <div className="w-10 h-10 rounded-xl bg-[#D9A75A]/12 border border-[#D9A75A]/25 text-[#D9A75A] flex items-center justify-center">
              <Wrench className="w-5 h-5" />
            </div>
            <h3 className="text-[15px] font-medium text-white">Predictive Maintenance</h3>
            <p className="text-[12.5px] text-[#8E8999] leading-relaxed">
              Risk scoring, urgent action checklists, inspection scheduling, and automated daily/weekly/monthly reports.
            </p>
          </div>
        </div>
      </main>

      <footer className="max-w-6xl w-full mx-auto pt-6 border-t border-white/[0.07] flex flex-col sm:flex-row items-center justify-between gap-3 text-[12px] text-[#8E8999] z-10">
        <div className="flex items-center gap-5">
          <span>Assets monitored: <strong className="text-white font-medium">{assetCount}</strong></span>
          <span>Open alerts: <strong className="text-[#E5808A] font-medium">{openAlerts}</strong></span>
        </div>
        <span>GridGuard AI</span>
      </footer>
    </div>
  );
}
