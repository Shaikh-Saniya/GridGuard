import React, { useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import Layout from './components/Layout';
import HomePage from './pages/HomePage';
import DashboardPage from './pages/DashboardPage';
import LiveMonitoringPage from './pages/LiveMonitoringPage';
import ElNinoPage from './pages/ElNinoPage';
import ThermalStressPage from './pages/ThermalStressPage';
import AnomalyPage from './pages/AnomalyPage';
import MaintenancePage from './pages/MaintenancePage';
import AlertsReportsPage from './pages/AlertsReportsPage';
import TransformerReplayPage from './pages/TransformerReplayPage';
import MotorMonitorPage from './pages/MotorMonitorPage';
import MotorReplayPage from './pages/MotorReplayPage';

export default function App() {
  const [workspace, setWorkspace] = useState('transformer');
  const [transformerId, setTransformerId] = useState('TX-101');
  const [motorSource, setMotorSource] = useState('LIVE');

  return (
    <BrowserRouter>
      <Layout
        workspace={workspace}
        setWorkspace={setWorkspace}
        transformerId={transformerId}
        setTransformerId={setTransformerId}
        motorSource={motorSource}
        setMotorSource={setMotorSource}
      >
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/dashboard" element={<DashboardPage transformerId={transformerId} />} />
          <Route path="/monitoring" element={<LiveMonitoringPage transformerId={transformerId} />} />
          <Route path="/el-nino" element={<ElNinoPage />} />
          <Route path="/thermal-stress" element={<ThermalStressPage transformerId={transformerId} />} />
          <Route path="/anomaly" element={<AnomalyPage transformerId={transformerId} />} />
          <Route path="/maintenance" element={<MaintenancePage transformerId={transformerId} />} />
          <Route path="/alerts" element={<AlertsReportsPage transformerId={transformerId} />} />
          <Route path="/replay" element={<TransformerReplayPage />} />
          <Route path="/motor/monitor" element={<MotorMonitorPage motorSource={motorSource} />} />
          <Route path="/motor/replay" element={<MotorReplayPage motorSource={motorSource} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
