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

export default function AppRouter() {
  return (
    <Routes>
      {/* Standalone hero landing page */}
      <Route path="/" element={<Home />} />

      {/* Platform pages with the persistent sidebar */}
      <Route path="/dashboard" element={<Layout><Dashboard /></Layout>} />
      <Route path="/live-monitoring" element={<Layout><LiveMonitoring /></Layout>} />
      <Route path="/el-nino-monitor" element={<Layout><ElNinoMonitor /></Layout>} />
      <Route path="/thermal-stress" element={<Layout><ThermalStress /></Layout>} />
      <Route path="/ai-anomaly-detection" element={<Layout><AIAnomalyDetection /></Layout>} />
      <Route path="/predictive-maintenance" element={<Layout><PredictiveMaintenance /></Layout>} />
      <Route path="/simulation" element={<Layout><DataSimulation /></Layout>} />
      <Route path="/alerts-reports" element={<Layout><AlertsReports /></Layout>} />
      <Route path="/monitor" element={<Layout><MotorMonitor /></Layout>} />
      <Route path="/monitor/rules" element={<Layout><MotorRules /></Layout>} />

      {/* Functionality ported from the documentation copy */}
      <Route path="/devices-sensors" element={<Layout><DevicesSensors /></Layout>} />
      <Route path="/settings" element={<Layout><Settings /></Layout>} />
    </Routes>
  );
}
