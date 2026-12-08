import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check } from 'lucide-react';
import TopBar from '../components/layout/TopBar';
import { useSampleData } from '../context/SampleDataContext';
import { motorApi } from '../services/motor_api';

export default function DevicesSensors({ onMenuClick }) {
  const navigate = useNavigate();
  const {
    sampleMode,
    assets,
    esp32Node,
    calibration,
    recalibrateEsp32,
  } = useSampleData();

  const [recalMsg, setRecalMsg] = useState('');
  const [liveMotor, setLiveMotor] = useState(null);

  const motorAsset = assets.find((a) => a.type === 'Motor') || assets[0];

  useEffect(() => {
    if (sampleMode) return;
    let active = true;
    Promise.all([
      motorApi.getLatest('motor-A', 'LIVE').catch(() => null),
      motorApi.getDataQuality('motor-A', 'LIVE').catch(() => null),
    ]).then(([latest, dq]) => {
      if (active && (latest || dq)) setLiveMotor({ latest, dq });
    });
    return () => { active = false; };
  }, [sampleMode]);

  const reading = sampleMode ? null : liveMotor?.latest?.reading;
  const dq = sampleMode ? null : liveMotor?.dq;
  const isNodeOnline = sampleMode ? esp32Node.online : Boolean(reading);
  const nodeLabel = sampleMode ? esp32Node.id : (reading?.device_id || 'motor-A');
  const lastReadingText = sampleMode
    ? `${esp32Node.lastReadingSec} s ago`
    : reading?.ts
      ? new Date(reading.ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
      : 'No data';
  const motorTemp = sampleMode ? (motorAsset.temperature ?? 34.9) : (reading?.t_motor ?? '--');
  const ambientTemp = sampleMode ? (motorAsset.ambientTemp ?? 28.3) : (reading?.t_amb ?? '--');
  const humidity = sampleMode ? (motorAsset.humidity ?? 61) : (reading?.humidity ?? '--');
  const voltage = sampleMode ? (motorAsset.voltage ?? 12.05) : (reading?.voltage_V ?? '--');
  const current = sampleMode
    ? (motorAsset.current ?? 0.21)
    : (reading?.current_mA != null ? Number((reading.current_mA / 1000).toFixed(2)) : '--');

  const handleRecalibrate = () => {
    recalibrateEsp32();
    setRecalMsg('Baseline recalibrated from running no-load samples');
    setTimeout(() => setRecalMsg(''), 3000);
  };

  const sensors = [
    {
      name: 'DS18B20',
      pin: 'D18',
      measures: 'Motor body temperature',
      lastValue: `${motorTemp} °C`,
      lastSeen: `${esp32Node.lastReadingSec} s`,
      status: 'OK',
    },
    {
      name: 'DHT22',
      pin: 'D4',
      measures: 'Ambient, humidity',
      lastValue: `${ambientTemp} °C · ${humidity} %`,
      lastSeen: `${esp32Node.lastReadingSec} s`,
      status: 'OK',
    },
    {
      name: 'INA219',
      pin: 'D21, D22',
      measures: 'Voltage, current, power',
      lastValue: `${voltage} V · ${current} A`,
      lastSeen: `${esp32Node.lastReadingSec} s`,
      status: 'OK',
    },
    {
      name: 'SW-420',
      pin: 'D27',
      measures: 'Vibration events',
      lastValue: '1 per 5 s',
      lastSeen: `${esp32Node.lastReadingSec} s`,
      status: 'OK',
    },
  ];

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Devices &"
        titleAccent="Sensors"
        subtitle="The ESP32 node on MOTOR-01, each sensor's health, and calibration"
        onMenuClick={onMenuClick}
      />

      {/* Top 3-Column Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Card 1: ESP32 node (4 cols) */}
        <div className="lg:col-span-4 gg-card-glow-green p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-[13.5px] font-medium text-[#E9E4F0]">ESP32 node</span>
              <span className={`inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-[11px] font-medium ${isNodeOnline ? 'gg-badge-normal' : 'gg-badge-neutral'}`}>
                <span className={`w-1.5 h-1.5 rounded-full ${isNodeOnline ? 'bg-[#6FCF97]' : 'bg-[#8E8999]'}`} />
                {isNodeOnline ? 'Online' : 'No live stream'}
              </span>
            </div>
            <h2 className="text-[30px] font-semibold text-white tracking-tight mt-3">
              {nodeLabel}
            </h2>
          </div>

          <div className="grid grid-cols-2 gap-2.5 mt-4">
            <div className="gg-card-inner px-3.5 py-2.5">
              <p className="text-[11px] text-[#8E8999]">Last reading</p>
              <p className="text-[13.5px] font-medium text-white mt-0.5">
                {lastReadingText}
              </p>
            </div>
            <div className="gg-card-inner px-3.5 py-2.5">
              <p className="text-[11px] text-[#8E8999]">Sends every</p>
              <p className="text-[13.5px] font-medium text-white mt-0.5">
                {sampleMode ? `${esp32Node.sendsEverySec} s` : (reading ? '1–5 s' : '--')}
              </p>
            </div>
            <div className="gg-card-inner px-3.5 py-2.5">
              <p className="text-[11px] text-[#8E8999]">Data quality</p>
              <p className="text-[13.5px] font-medium text-white mt-0.5">
                {sampleMode ? `${esp32Node.wifiDbm} dBm · ${esp32Node.wifiQuality}` : (dq?.score != null ? `${dq.score}%` : '--')}
              </p>
            </div>
            <div className="gg-card-inner px-3.5 py-2.5">
              <p className="text-[11px] text-[#8E8999]">Valid sensors</p>
              <p className="text-[13.5px] font-medium text-white mt-0.5">
                {sampleMode ? `${esp32Node.uptimeMin} min` : (dq ? `${dq.valid_sensors ?? 0} / ${dq.total_sensors ?? 5}` : '--')}
              </p>
            </div>
          </div>
        </div>

        {/* Card 2: Calibration (4 cols) */}
        <div className="lg:col-span-4 gg-card p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-[13.5px] font-medium text-[#E9E4F0]">Calibration</span>
              <span className="text-[11.5px] font-medium text-[#6FCF97]">
                {sampleMode ? calibration.status : (reading ? 'Live baseline' : 'Awaiting stream')}
              </span>
            </div>

            <div className="divide-y divide-white/[0.06] text-[12px]">
              <div className="py-2.5 flex items-center justify-between">
                <span className="text-[#8E8999]">Normal current</span>
                <span className="text-white font-medium tabular-nums">
                  {sampleMode ? calibration.normalCurrent : current} A
                </span>
              </div>
              <div className="py-2.5 flex items-center justify-between">
                <span className="text-[#8E8999]">Normal voltage</span>
                <span className="text-white font-medium tabular-nums">
                  {sampleMode ? calibration.normalVoltage : voltage} V
                </span>
              </div>
              <div className="py-2.5 flex items-center justify-between">
                <span className="text-[#8E8999]">Normal body temperature</span>
                <span className="text-white font-medium tabular-nums">
                  {sampleMode ? calibration.normalBodyTemp : motorTemp} °C
                </span>
              </div>
              <div className="py-2.5 flex items-center justify-between">
                <span className="text-[#8E8999]">Samples used</span>
                <span className="text-white font-medium">{sampleMode ? calibration.samplesUsed : (reading ? 'Live window' : '--')}</span>
              </div>
            </div>
          </div>

          <div className="mt-4 space-y-2">
            <button
              onClick={handleRecalibrate}
              className="w-full py-2.5 px-4 rounded-full text-[12px] font-medium gg-pill-outline cursor-pointer"
            >
              Recalibrate (motor running, no load)
            </button>
            {recalMsg && (
              <p className="text-[11px] text-[#6FCF97] flex items-center justify-center gap-1">
                <Check className="w-3 h-3" />
                {recalMsg}
              </p>
            )}
          </div>
        </div>

        {/* Card 3: Data path (4 cols) */}
        <div className="lg:col-span-4 gg-card-glow-plum p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-[13.5px] font-medium text-[#E9E4F0]">Data path</span>
              <button
                onClick={() => navigate('/monitor/rules')}
                className="text-[11.5px] text-[#C8A6DC] hover:underline cursor-pointer"
              >
                Motor rules R1–R7
              </button>
            </div>

            <div className="divide-y divide-white/[0.06] text-[12.5px]">
              {[
                {
                  label: 'Sensors → ESP32',
                  value: sampleMode ? '4 of 4' : (dq ? `${dq.valid_sensors ?? 0} of ${dq.total_sensors ?? 5}` : '--'),
                  dot: isNodeOnline ? 'bg-[#6FCF97]' : 'bg-[#8E8999]',
                },
                { label: 'ESP32 → backend', value: sampleMode ? 'HTTP 201' : (reading ? 'Connected' : 'Idle'), dot: isNodeOnline ? 'bg-[#6FCF97]' : 'bg-[#8E8999]' },
                { label: 'Backend → dashboard', value: 'WebSocket', dot: 'bg-[#6FCF97]' },
                {
                  label: 'AI window',
                  value: sampleMode ? `${esp32Node.aiWindowCount} of ${esp32Node.aiWindowTotal}` : (dq?.score != null ? `DQ ${dq.score}%` : '--'),
                  dot: 'bg-[#D9A75A]',
                },
              ].map((step) => (
                <div key={step.label} className="py-3.5 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className={`w-2 h-2 rounded-full ${step.dot}`} />
                    <span className="text-[#E6E1EE]">{step.label}</span>
                  </div>
                  <span className="text-white font-medium tabular-nums">{step.value}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Middle Sensors Table */}
      <div className="gg-card p-5">
        <h3 className="text-[14.5px] font-medium text-[#E9E4F0] mb-4">Sensors</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-white/[0.07] text-[11.5px] font-normal text-[#8E8999]">
                <th className="pb-3 pr-4 font-normal">Sensor</th>
                <th className="pb-3 pr-4 font-normal">ESP32 pin</th>
                <th className="pb-3 pr-4 font-normal">Measures</th>
                <th className="pb-3 pr-4 font-normal">Last value</th>
                <th className="pb-3 pr-4 font-normal">Last seen</th>
                <th className="pb-3 text-right font-normal">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05] text-[12.5px]">
              {sensors.map((s) => (
                <tr key={s.name} className="hover:bg-white/[0.015] transition-colors">
                  <td className="py-3.5 pr-4 font-medium text-white">{s.name}</td>
                  <td className="py-3.5 pr-4 text-[#B9B3C4]">{s.pin}</td>
                  <td className="py-3.5 pr-4 text-[#E6E1EE]">{s.measures}</td>
                  <td className="py-3.5 pr-4 text-white tabular-nums">{s.lastValue}</td>
                  <td className="py-3.5 pr-4 text-[#B9B3C4] tabular-nums">{s.lastSeen}</td>
                  <td className="py-3.5 text-right">
                    <span className="px-3 py-0.5 rounded-full text-[11px] font-medium gg-badge-normal">
                      {s.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Bottom Troubleshooting Card */}
      <div className="gg-card p-5 space-y-4">
        <h3 className="text-[14px] font-medium text-[#E9E4F0]">If something goes offline</h3>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
          {[
            {
              title: 'Node offline',
              body: 'Check the hotspot is 2.4 GHz and the laptop IP in the firmware is current.',
            },
            {
              title: 'Sensor shows no value',
              body: 'Recheck its data wire and pull-up resistor; the last good value is held briefly.',
            },
            {
              title: 'Current is negative',
              body: 'Swap the INA219 VIN+ and VIN− wires.',
            },
          ].map((tip) => (
            <div key={tip.title} className="gg-card-inner p-4 space-y-1.5">
              <p className="text-[12.5px] font-medium text-white">{tip.title}</p>
              <p className="text-[11.5px] text-[#8E8999] leading-relaxed">{tip.body}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
