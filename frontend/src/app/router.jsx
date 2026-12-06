import React from 'react';
import { Route, Routes } from 'react-router-dom';
import Layout from '../components/layout/Layout';

import Home from '../features/dashboard/pages/Home';
import Dashboard from '../features/dashboard/pages/Dashboard';
import LiveMonitoring from '../features/telemetry/pages/LiveMonitoring';
import ElNinoMonitor from '../features/environment/pages/ElNinoMonitor';
import ThermalStress from '../features/thermal-stress/pages/ThermalStress';
import AIAnomalyDetection from '../features/anomaly/pages/AIAnomalyDetection';
import PredictiveMaintenance from '../features/maintenance/pages/PredictiveMaintenance';
import DataSimulation from '../features/simulation/pages/DataSimulation';
import AlertsReports from '../features/alerts/pages/AlertsReports';
import MotorMonitor from '../features/motor/pages/Monitor';
import MotorRules from '../features/motor/pages/Rules';
import DevicesSensors from '../features/devices/pages/DevicesSensors';
import Settings from '../features/settings/pages/Settings';
import TransformerDemo from '../features/transformer/pages/TransformerDemo';

export default function AppRouter() {
  return (
    <Routes>
      {/* Standalone hero landing page */}
      <Route path="/" element={<Home />} />

      {/* Platform pages with the persistent sidebar */}
      <Route path="/dashboard" element={<Layout><Dashboard /></Layout>} />
      <Route path="/transformer/dashboard" element={<Layout><Dashboard /></Layout>} />
      <Route path="/transformer/asset-information" element={<Layout><DevicesSensors /></Layout>} />
      <Route path="/transformer/live-monitoring" element={<Layout><LiveMonitoring /></Layout>} />
      <Route path="/transformer/thermal-climate" element={<Layout><ThermalStress /></Layout>} />
      <Route path="/transformer/ai-anomaly" element={<Layout><AIAnomalyDetection /></Layout>} />
      <Route path="/transformer/demo" element={<Layout><TransformerDemo /></Layout>} />
      <Route path="/transformer/predictive-health" element={<Layout><PredictiveMaintenance /></Layout>} />
      <Route path="/transformer/simulation" element={<Layout><DataSimulation /></Layout>} />
      <Route path="/transformer/alerts" element={<Layout><AlertsReports /></Layout>} />
      <Route path="/transformer/devices" element={<Layout><DevicesSensors /></Layout>} />
      <Route path="/live-monitoring" element={<Layout><LiveMonitoring /></Layout>} />
      <Route path="/el-nino-monitor" element={<Layout><ElNinoMonitor /></Layout>} />
      <Route path="/thermal-stress" element={<Layout><ThermalStress /></Layout>} />
      <Route path="/ai-anomaly-detection" element={<Layout><AIAnomalyDetection /></Layout>} />
      <Route path="/predictive-maintenance" element={<Layout><PredictiveMaintenance /></Layout>} />
      <Route path="/simulation" element={<Layout><DataSimulation /></Layout>} />
      <Route path="/alerts-reports" element={<Layout><AlertsReports /></Layout>} />
      <Route path="/monitor" element={<Layout><MotorMonitor /></Layout>} />
      <Route path="/motor/dashboard" element={<Layout><MotorMonitor /></Layout>} />
      <Route path="/motor/live-monitoring" element={<Layout><MotorMonitor /></Layout>} />
      <Route path="/monitor/rules" element={<Layout><MotorRules /></Layout>} />
      <Route path="/motor/asset-information" element={<Layout><DevicesSensors /></Layout>} />

      {/* Functionality ported from the documentation copy */}
      <Route path="/devices-sensors" element={<Layout><DevicesSensors /></Layout>} />
      <Route path="/settings" element={<Layout><Settings /></Layout>} />
    </Routes>
  );
}
