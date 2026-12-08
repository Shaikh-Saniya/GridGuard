import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Cpu, Thermometer, Activity, Wrench, ArrowRight } from 'lucide-react';
import { api } from '../services/api';

export default function HomePage() {
  const [env, setEnv] = useState(null);
  const [envErr, setEnvErr] = useState(null);

  useEffect(() => {
    api.getEnvSummary().then(setEnv).catch((e) => setEnvErr(e.message));
  }, []);

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div className="gg-hero p-8 relative overflow-hidden">
        <div className="flex justify-between items-start gap-4">
          <div className="max-w-2xl">
            <p className="text-[11px] uppercase tracking-[0.2em] text-[#b8adc2] mb-3">
              GridGuard AI · PowerSentinel
            </p>
            <h1 className="text-3xl md:text-4xl font-semibold leading-tight tracking-tight">
              AI-Based Predictive Maintenance for Power Grid Infrastructure under{' '}
              <span className="text-[#d4b2d8]">El Niño-induced Thermal Stress</span>
            </h1>
            <p className="text-sm text-[#b8adc2] mt-3">
              Monitoring transformer and motor health in real time using IoT sensors, climate data,
              and frozen 5-feature LSTM-VAE anomaly detection.
            </p>
          </div>
          <div className="gg-card px-4 py-2.5 text-right shrink-0">
            {env ? (
              <>
                <div className="text-lg font-semibold text-[#d4b2d8]">{env.current_temp ?? '--'} °C</div>
                <div className="text-[11px] text-[#9b8ea8]">{env.status || 'Climate Active'}</div>
              </>
            ) : (
              <div className="text-xs text-rose-300">{envErr || 'Loading climate...'}</div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 mt-8">
          {[
            { icon: Activity, title: 'IoT Sensors', desc: 'Reads temperature, vibration, current and voltage in real time' },
            { icon: Cpu, title: 'AI Anomaly Detection', desc: 'Frozen 5-feature LSTM-VAE scores 96-reading windows' },
            { icon: Thermometer, title: 'Thermal Stress Analysis', desc: 'Measures ambient heatwave impact on transformer rise' },
            { icon: Wrench, title: 'Predictive Maintenance', desc: 'Turns risk into clear actions and inspection timelines' },
          ].map((c) => {
            const Icon = c.icon;
            return (
              <div key={c.title} className="gg-card p-4">
                <div className="w-8 h-8 rounded-lg bg-[#d4b2d8]/15 flex items-center justify-center mb-3">
                  <Icon className="w-4 h-4 text-[#d4b2d8]" />
                </div>
                <div className="text-sm font-medium">{c.title}</div>
                <p className="text-xs text-[#9b8ea8] mt-1">{c.desc}</p>
              </div>
            );
          })}
        </div>

        <div className="mt-6">
          <Link
            to="/dashboard"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#d4b2d8] text-[#140e1a] text-xs font-semibold hover:bg-[#e3c8e6] transition"
          >
            Go to Dashboard <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      </div>

      <div className="gg-card p-6">
        <h2 className="text-sm font-semibold mb-4">How it works</h2>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4 text-xs text-[#b8adc2]">
          <div><span className="text-[#d4b2d8] font-semibold mr-2">1.</span>ESP32 + sensors stream telemetry</div>
          <div><span className="text-[#d4b2d8] font-semibold mr-2">2.</span>FastAPI backend validates &amp; runs Layer 1 rules</div>
          <div><span className="text-[#d4b2d8] font-semibold mr-2">3.</span>LSTM-VAE scores each 96-reading window</div>
          <div><span className="text-[#d4b2d8] font-semibold mr-2">4.</span>Layer 3 &amp; Dashboard surface incidents live</div>
        </div>
      </div>
    </div>
  );
}
