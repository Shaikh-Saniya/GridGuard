import React, { createContext, useContext, useState } from 'react';

const SampleDataContext = createContext();

const INITIAL_ASSETS = [
  {
    id: 'TX-101',
    name: 'TX-101',
    type: 'Transformer',
    subtitle: 'Transformer · dataset',
    status: 'Critical',
    risk: 80,
    healthScore: 20,
    tempLabel: 'Oil temp',
    temperature: 68.2,
    ambientTemp: 36.4,
    vibration: 2.35,
    current: 156.8,
    voltage: 228.4,
    humidity: 58,
    thermalStressIndex: 0.78,
    thermalStressLevel: 'High',
    aiLabel: 'Anomaly',
    reconstructionError: 0.3155,
    threshold: 0.2432,
    nextInspectionDays: 3,
  },
  {
    id: 'MOTOR-01',
    name: 'MOTOR-01',
    type: 'Motor',
    subtitle: 'Prototype motor · live',
    status: 'Normal',
    risk: 12,
    healthScore: 88,
    tempLabel: 'Body temp',
    temperature: 34.9,
    ambientTemp: 28.3,
    vibration: 0.42,
    current: 0.21,
    voltage: 12.05,
    power: 2.53,
    humidity: 61,
    thermalStressIndex: 0.24,
    thermalStressLevel: 'Low',
    aiLabel: 'Normal',
    reconstructionError: 0.142,
    threshold: 0.2432,
    nextInspectionDays: 21,
  },
];

const INITIAL_ALERTS = [
  {
    id: 'alt-1',
    title: 'High Temperature',
    time: '3:45 PM',
    date: 'Sep 28, 2026',
    transformer_id: 'TX-101',
    message: 'Transformer temperature reached 68.2 °C',
    severity: 'CRITICAL',
    acknowledged: false,
  },
  {
    id: 'alt-2',
    title: 'High Temperature',
    time: '3:25 PM',
    date: 'Sep 28, 2026',
    transformer_id: 'TX-101',
    message: 'Transformer temperature reached 68.2 °C',
    severity: 'CRITICAL',
    acknowledged: true,
  },
  {
    id: 'alt-3',
    title: 'High Temperature',
    time: '7:27 PM',
    date: 'Sep 27, 2026',
    transformer_id: 'TX-101',
    message: 'Transformer temperature reached 69.4 °C',
    severity: 'CRITICAL',
    acknowledged: true,
  },
  {
    id: 'alt-4',
    title: 'High Temperature',
    time: '3:58 PM',
    date: 'Sep 26, 2026',
    transformer_id: 'TX-101',
    message: 'Transformer temperature reached 68.4 °C',
    severity: 'HIGH',
    acknowledged: false,
  },
  {
    id: 'alt-5',
    title: 'High Vibration',
    time: '8:21 AM',
    date: 'Sep 26, 2026',
    transformer_id: 'TX-101',
    message: 'Vibration level is 2.35 mm/s',
    severity: 'WARNING',
    acknowledged: false,
  },
  {
    id: 'alt-6',
    title: 'High Thermal Stress',
    time: '8:16 AM',
    date: 'Sep 26, 2026',
    transformer_id: 'TX-101',
    message: 'Thermal stress index is 0.78',
    severity: 'WARNING',
    acknowledged: false,
  },
];

const INITIAL_MAINTENANCE_ACTIONS = [
  { id: 'act-1', label: 'Inspect cooling system', priority: 'Urgent', done: true },
  { id: 'act-2', label: 'Check transformer oil condition', priority: 'Urgent', done: false },
  { id: 'act-3', label: 'Verify load balancing', priority: 'Soon', done: false },
  { id: 'act-4', label: 'Monitor temperature closely', priority: 'Ongoing', done: false },
];

const INITIAL_RECONSTRUCTION_24 = [
  0.15, 0.165, 0.142, 0.175, 0.185, 0.168, 0.195, 0.205,
  0.188, 0.215, 0.228, 0.242, 0.262, 0.254, 0.285, 0.296,
  0.278, 0.305, 0.314, 0.294, 0.324, 0.312, 0.332, 0.3155,
].map((val, i) => ({
  idx: i + 1,
  label: i === 0 ? 'oldest' : i === 23 ? 'latest' : `R-${i + 1}`,
  value: val,
  is_anomaly: val > 0.2432,
}));

const HEALTH_TREND_7D = [
  { label: '6 d ago', tx101: 62, motor01: 93 },
  { label: '5 d ago', tx101: 58, motor01: 92 },
  { label: '4 d ago', tx101: 54, motor01: 94 },
  { label: '3 d ago', tx101: 49, motor01: 91 },
  { label: '2 d ago', tx101: 41, motor01: 93 },
  { label: '1 d ago', tx101: 33, motor01: 92 },
  { label: 'today', tx101: 20, motor01: 91 },
];

const HEALTH_TREND_24H = [
  { label: '24h ago', tx101: 42, motor01: 92 },
  { label: '20h ago', tx101: 39, motor01: 91 },
  { label: '16h ago', tx101: 35, motor01: 92 },
  { label: '12h ago', tx101: 31, motor01: 93 },
  { label: '8h ago', tx101: 27, motor01: 91 },
  { label: '4h ago', tx101: 23, motor01: 90 },
  { label: 'now', tx101: 20, motor01: 88 },
];

const HEALTH_TREND_30D = [
  { label: '30 d ago', tx101: 82, motor01: 95 },
  { label: '25 d ago', tx101: 77, motor01: 94 },
  { label: '20 d ago', tx101: 71, motor01: 94 },
  { label: '15 d ago', tx101: 66, motor01: 93 },
  { label: '10 d ago', tx101: 58, motor01: 92 },
  { label: '5 d ago', tx101: 44, motor01: 91 },
  { label: 'today', tx101: 20, motor01: 88 },
];

export function SampleDataProvider({ children }) {
  const [sampleMode, setSampleMode] = useState(false);
  const [assets, setAssets] = useState(INITIAL_ASSETS);
  const [selectedAssetId, setSelectedAssetId] = useState('TX-101');
  const [alerts, setAlerts] = useState(INITIAL_ALERTS);
  const [maintenanceActions, setMaintenanceActions] = useState(INITIAL_MAINTENANCE_ACTIONS);
  const [maintenanceLogs, setMaintenanceLogs] = useState([]);
  const [scheduledInspection, setScheduledInspection] = useState(null);
  const [calibration, setCalibration] = useState({
    normalCurrent: 0.21,
    normalVoltage: 12.05,
    normalBodyTemp: 34.3,
    samplesUsed: '12 over 60 s',
    status: 'Measured',
    lastCalibrated: 'Just now',
  });
  const [esp32Node, setEsp32Node] = useState({
    id: 'esp32-01',
    online: true,
    lastReadingSec: 2,
    sendsEverySec: 5,
    wifiDbm: -55,
    wifiQuality: 'good',
    uptimeMin: 42,
    aiWindowCount: 84,
    aiWindowTotal: 96,
  });

  const selectedAsset = assets.find((a) => a.id === selectedAssetId) || assets[0];

  const acknowledgeAlert = (id) => {
    setAlerts((prev) =>
      prev.map((a) => (a.id === id ? { ...a, acknowledged: true } : a))
    );
  };

  const toggleMaintenanceAction = (id) => {
    setMaintenanceActions((prev) =>
      prev.map((act) => (act.id === id ? { ...act, done: !act.done } : act))
    );
  };

  const addMaintenanceLog = (entry) => {
    setMaintenanceLogs((prev) => [
      {
        id: `log-${Date.now()}`,
        assetId: selectedAssetId,
        date: new Date().toLocaleString([], {
          month: 'short',
          day: 'numeric',
          year: 'numeric',
          hour: '2-digit',
          minute: '2-digit',
        }),
        ...entry,
      },
      ...prev,
    ]);
  };

  const addAsset = (newAsset) => {
    const id = newAsset.id.trim().toUpperCase();
    if (!id || assets.some((a) => a.id === id)) return false;
    const isMotor = newAsset.type === 'Motor';
    setAssets((prev) => [
      ...prev,
      {
        id,
        name: id,
        type: newAsset.type,
        subtitle: `${newAsset.type} · ${newAsset.source || 'simulated'}`,
        status: 'Normal',
        risk: 14,
        healthScore: 86,
        tempLabel: isMotor ? 'Body temp' : 'Oil temp',
        temperature: isMotor ? 35.4 : 44.2,
        ambientTemp: 28.5,
        vibration: isMotor ? 0.55 : 0.72,
        current: isMotor ? 0.24 : 112.0,
        voltage: isMotor ? 12.1 : 230.0,
        humidity: 54,
        thermalStressIndex: 0.26,
        thermalStressLevel: 'Low',
        aiLabel: 'Normal',
        reconstructionError: 0.148,
        threshold: 0.2432,
        nextInspectionDays: 14,
      },
    ]);
    return true;
  };

  const simulateTelemetryTick = (targetId = selectedAssetId) => {
    setAssets((prev) =>
      prev.map((asset) => {
        if (asset.id !== targetId) return asset;
        const deltaT = Number(((Math.random() - 0.45) * 1.4).toFixed(1));
        const nextTemp = Number(Math.max(25, asset.temperature + deltaT).toFixed(1));
        const nextVib = Number(Math.max(0.15, asset.vibration + (Math.random() - 0.48) * 0.18).toFixed(2));
        const nextErr = Number(Math.max(0.08, asset.reconstructionError + (Math.random() - 0.45) * 0.025).toFixed(4));
        const isCrit = nextTemp > 62 || nextErr > 0.28;
        const nextRisk = isCrit ? Math.min(95, Math.max(68, Math.round(nextTemp * 1.15))) : Math.min(35, Math.max(8, Math.round(nextTemp * 0.35)));
        return {
          ...asset,
          temperature: nextTemp,
          vibration: nextVib,
          reconstructionError: nextErr,
          risk: nextRisk,
          healthScore: 100 - nextRisk,
          status: isCrit ? 'Critical' : 'Normal',
          aiLabel: nextErr > asset.threshold ? 'Anomaly' : 'Normal',
        };
      })
    );
  };

  const applySimulationOverride = (targetId, overrides) => {
    setAssets((prev) =>
      prev.map((asset) => {
        if (asset.id !== targetId) return asset;
        const merged = { ...asset, ...overrides };
        const isCrit =
          merged.temperature > 60 ||
          merged.vibration > 1.8 ||
          merged.reconstructionError > merged.threshold;
        const risk =
          overrides.risk ??
          (isCrit ? Math.min(96, Math.round((merged.temperature / 75) * 85)) : 14);
        return {
          ...merged,
          risk,
          healthScore: 100 - risk,
          status: isCrit ? 'Critical' : 'Normal',
          aiLabel: merged.reconstructionError > merged.threshold ? 'Anomaly' : 'Normal',
        };
      })
    );
  };

  const recalibrateEsp32 = () => {
    const motor = assets.find((a) => a.type === 'Motor');
    setCalibration({
      normalCurrent: motor ? Number(motor.current.toFixed(2)) : 0.21,
      normalVoltage: motor ? Number(motor.voltage.toFixed(2)) : 12.05,
      normalBodyTemp: motor ? Number((motor.temperature - 0.5).toFixed(1)) : 34.3,
      samplesUsed: '12 over 60 s',
      status: 'Measured',
      lastCalibrated: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    });
  };

  return (
    <SampleDataContext.Provider
      value={{
        sampleMode,
        setSampleMode,
        assets,
        selectedAsset,
        selectedAssetId,
        setSelectedAssetId,
        alerts,
        acknowledgeAlert,
        maintenanceActions,
        toggleMaintenanceAction,
        maintenanceLogs,
        addMaintenanceLog,
        scheduledInspection,
        setScheduledInspection,
        calibration,
        recalibrateEsp32,
        esp32Node,
        setEsp32Node,
        addAsset,
        simulateTelemetryTick,
        applySimulationOverride,
        healthTrends: {
          '24 h': HEALTH_TREND_24H,
          '7 d': HEALTH_TREND_7D,
          '30 d': HEALTH_TREND_30D,
        },
        reconstructionHistory24: INITIAL_RECONSTRUCTION_24,
      }}
    >
      {children}
    </SampleDataContext.Provider>
  );
}

export const useSampleData = () => useContext(SampleDataContext);
