import React from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { ActiveReplayProvider } from './context/ActiveReplayContext';
import { TransformerStatusProvider } from './context/TransformerStatusContext';
import { MotorProvider } from './context/MotorContext';
import { TransformerProvider } from './context/TransformerContext';
import { SampleDataProvider } from './context/SampleDataContext';
import Layout from './components/layout/Layout';

import Home from './pages/Home';
import Dashboard from './pages/Dashboard';
import LiveMonitoring from './pages/LiveMonitoring';
import ThermalStress from './pages/ThermalStress';
import AIAnomalyDetection from './pages/AIAnomalyDetection';
import PredictiveMaintenance from './pages/PredictiveMaintenance';
import DataSimulation from './pages/DataSimulation';
import AlertsReports from './pages/AlertsReports';
import DevicesSensors from './pages/DevicesSensors';
import ElNinoMonitor from './pages/ElNinoMonitor';
import TransformerDemo from './pages/TransformerDemo';
import MotorAlerts from './pages/motor/Alerts';
import MotorDashboard from './pages/motor/Dashboard';
import MotorDevices from './pages/motor/Devices';
import MotorHealth from './pages/motor/Health';
import MotorHistory from './pages/motor/History';
import MotorMonitor from './pages/motor/Monitor';
import MotorReplay from './pages/motor/Replay';
import MotorRules from './pages/motor/Rules';
import MotorSimulation from './pages/motor/Simulation';
import Settings from './pages/Settings';

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ActiveReplayProvider>
          <TransformerStatusProvider>
          <MotorProvider>
            <TransformerProvider>
            <SampleDataProvider>
            <MotorProvider>
            <Routes>
              <Route path="/" element={<Home />} />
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
              <Route path="/thermal-stress" element={<Layout><ThermalStress /></Layout>} />
              <Route path="/el-nino-monitor" element={<Layout><ElNinoMonitor /></Layout>} />
              <Route path="/ai-anomaly-detection" element={<Layout><AIAnomalyDetection /></Layout>} />
              <Route path="/predictive-maintenance" element={<Layout><PredictiveMaintenance /></Layout>} />
              <Route path="/simulation" element={<Layout><DataSimulation /></Layout>} />
              <Route path="/alerts-reports" element={<Layout><AlertsReports /></Layout>} />
              <Route path="/monitor" element={<Layout><MotorMonitor /></Layout>} />
              <Route path="/motor/monitor" element={<Layout><MotorMonitor /></Layout>} />
              <Route path="/motor/live" element={<Layout><MotorMonitor /></Layout>} />
              <Route path="/motor/live-monitoring" element={<Layout><MotorMonitor /></Layout>} />
              <Route path="/motor/dashboard" element={<Layout><MotorDashboard /></Layout>} />
              <Route path="/motor/health" element={<Layout><MotorHealth /></Layout>} />
              <Route path="/motor/alerts" element={<Layout><MotorAlerts /></Layout>} />
              <Route path="/motor/simulation" element={<Layout><MotorSimulation /></Layout>} />
              <Route path="/motor/replay" element={<Layout><MotorReplay /></Layout>} />
              <Route path="/motor/history" element={<Layout><MotorHistory /></Layout>} />
              <Route path="/motor/devices" element={<Layout><MotorDevices /></Layout>} />
              <Route path="/motor/asset-information" element={<Layout><DevicesSensors /></Layout>} />
              <Route path="/motor/rules" element={<Layout><MotorRules /></Layout>} />
              <Route path="/devices-sensors" element={<Layout><DevicesSensors /></Layout>} />
              <Route path="/monitor/rules" element={<Layout><MotorRules /></Layout>} />
              <Route path="/settings" element={<Layout><Settings /></Layout>} />
            </Routes>
            </MotorProvider>
            </SampleDataProvider>
            </TransformerProvider>
          </MotorProvider>
          </TransformerStatusProvider>
        </ActiveReplayProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
