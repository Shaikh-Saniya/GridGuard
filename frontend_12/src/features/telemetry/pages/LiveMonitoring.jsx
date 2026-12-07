import React, { useState, useEffect } from 'react';
import Header from '../../../components/layout/Header';
import SensorLineChart from '../../../components/charts/SensorLineChart';
import Transformer3DView from '../../../components/visualization/Transformer3DView';
import { Thermometer, Activity, Zap, Droplet, Radio, Flame } from 'lucide-react';
import { useTransformer } from '../../../contexts/TransformerContext';
import { api } from '../../../services/apiClient';
import { TelemetryWebSocket } from '../../../services/websocketClient';

export default function LiveMonitoring() {
  const { selectedTransformer } = useTransformer();
  const [readings, setReadings] = useState(null);
  const [tempHistory, setTempHistory] = useState([]);
  const [vibHistory, setVibHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [historyError, setHistoryError] = useState(null);
  const [incident, setIncident] = useState(null);
  const [incidentError, setIncidentError] = useState(null);

  const applyIncidentUpdate = (nextIncident) => {
    if (!nextIncident?.incident_id) return;
    setIncident((current) => {
      if (
        current?.last_updated
        && nextIncident.last_updated
        && current.last_updated > nextIncident.last_updated
      ) {
        return current;
      }
      return nextIncident;
    });
  };

  useEffect(() => {
    setLoading(true);
    setError(null);

    const loadSnapshot = async () => {
      try {
        const summary = await api.getDashboardSummary(selectedTransformer);
        let history = [];
        try {
          history = await api.getTelemetryHistory(selectedTransformer, '24h');
          setHistoryError(null);
        } catch (historyErr) {
          setHistoryError(historyErr.message || 'Telemetry history is unavailable.');
        }
        if (!Array.isArray(history)) history = [];
        setReadings({
          temperature: summary.temperature,
          vibration: summary.vibration,
          current: summary.load_current,
          voltage: summary.voltage,
          humidity: summary.humidity,
          thermal_stress_index: summary.thermal_stress_index,
          thermal_stress_level: summary.thermal_stress_level,
          status: summary.status || 'UNKNOWN',
          ambient_temperature: history[0]?.ambient_temperature ?? null,
          last_updated: summary.last_updated?.replace('\n', ' ') || '--'
        });

        try {
          const incidentResponse = await api.getTransformerIncidents();
          const candidates = [
            ...(incidentResponse.active_incidents || []),
            ...(incidentResponse.recent_incidents || [])
          ].filter((item) => item.device_id === selectedTransformer);
          candidates.sort((left, right) =>
            String(right.last_updated || right.first_triggered || '')
              .localeCompare(String(left.last_updated || left.first_triggered || ''))
          );
          if (candidates[0]) {
            const detail = await api.getTransformerIncident(candidates[0].incident_id);
            applyIncidentUpdate(detail);
          } else {
            setIncident(null);
          }
          setIncidentError(null);
        } catch (incidentErr) {
          setIncidentError(incidentErr.message || 'Incident details are unavailable.');
        }

        if (history && history.length > 0) {
          const chronological = [...history].reverse().slice(-10);
          const formattedTemp = chronological.map(r => ({
            time: new Date(r.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
            temp: r.temperature
          }));
          const formattedVib = chronological.map(r => ({
            time: new Date(r.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
            vib: r.vibration
          }));
          setTempHistory(formattedTemp);
          setVibHistory(formattedVib);
        } else {
          setTempHistory([]);
          setVibHistory([]);
        }

        setError(null);
        setLoading(false);
      } catch (err) {
        console.error('Failed to load initial telemetry:', err);
        setError(err.message || 'Unable to connect to telemetry service.');
        setLoading(false);
      }
    };

    loadSnapshot();
    const polling = setInterval(loadSnapshot, 5000);

    // Connect WebSocket
    const ws = new TelemetryWebSocket(selectedTransformer, (msg) => {
      if (msg.event === 'incident.updated' && msg.incident?.device_id === selectedTransformer) {
        applyIncidentUpdate(msg.incident);
      }
      if (msg.temperature !== undefined) {
        const timeStr = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        setReadings(prev => ({
          temperature: msg.temperature,
          vibration: msg.vibration ?? prev?.vibration,
          current: msg.current ?? msg.load_current ?? prev?.current,
          voltage: msg.voltage ?? prev?.voltage,
          humidity: msg.humidity ?? prev?.humidity,
          thermal_stress_index: msg.thermal_stress_index ?? prev?.thermal_stress_index,
          thermal_stress_level: msg.thermal_stress_level ?? prev?.thermal_stress_level,
          status: msg.status ?? prev?.status,
          ambient_temperature: msg.ambient_temperature ?? prev?.ambient_temperature,
          last_updated: new Date().toLocaleTimeString()
        }));
        setTempHistory(prev => [...prev.slice(-9), { time: timeStr, temp: msg.temperature }]);
        if (msg.vibration !== undefined) {
          setVibHistory(prev => [...prev.slice(-9), { time: timeStr, vib: msg.vibration }]);
        }
      }
    });

    ws.connect();
    return () => {
      ws.disconnect();
      clearInterval(polling);
    };
  }, [selectedTransformer]);

  if (loading) {
    return (
      <div className="space-y-6 animate-pulse">
        <Header 
          title="Live Monitoring" 
          subtitle="Real-time transformer sensor data stream" 
        />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="h-44 bg-slate-800/40 rounded-xl" />
          <div className="h-44 bg-slate-800/40 rounded-xl" />
        </div>
        <div className="h-64 bg-slate-800/40 rounded-xl" />
      </div>
    );
  }

  if (error || !readings) {
    return (
      <div className="space-y-6">
        <Header 
          title="Live Monitoring" 
          subtitle="Real-time transformer sensor data stream" 
        />
        <div className="gridguard-card p-6 border-l-4 border-red-500 bg-red-950/20 text-slate-200">
          <h3 className="text-base font-bold text-red-400 mb-1">Telemetry Unavailable</h3>
          <p className="text-xs text-slate-400">{error || 'No telemetry data available for current transformer.'}</p>
        </div>
        <Transformer3DView
          assetId={selectedTransformer}
          temperature={null}
          vibration={null}
          current={null}
          voltage={null}
          humidity={null}
          status="UNKNOWN"
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <Header 
          title="Live Monitoring" 
          subtitle={`Real-time sensor stream for ${selectedTransformer}`} 
        />
      </div>

      {/* Top Sparkline Charts */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <SensorLineChart
          title="Temperature (°C)"
          data={tempHistory}
          dataKey="temp"
          color="#EF4444"
          unit="°C"
        />
        <SensorLineChart
          title="Vibration (mm/s)"
          data={vibHistory}
          dataKey="vib"
          color="#22D3EE"
          unit="mm/s"
        />
      </div>

      {/* Middle Section: Transformer 3D View + Side Sensor Readings Card */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <Transformer3DView 
            assetId={selectedTransformer}
            temperature={readings.temperature}
            vibration={readings.vibration}
            current={readings.current}
            voltage={readings.voltage}
            humidity={readings.humidity}
            status={readings.status}
          />
        </div>

        {/* Side Sensor Readings Card */}
        <div className="gridguard-card p-6 flex flex-col justify-between space-y-4">
          <h3 className="text-sm font-bold text-slate-300 uppercase tracking-wider">
            Sensor Readings
          </h3>

          <div className="space-y-4">
            <div className="flex items-center justify-between p-3 rounded-lg bg-[#0B0F17] border border-slate-800">
              <div className="flex items-center gap-3">
                <Thermometer className="w-5 h-5 text-red-400" />
                <span className="text-xs text-slate-400 font-medium">Temperature</span>
              </div>
              <span className="text-lg font-bold text-white">{readings.temperature ?? '--'} °C</span>
            </div>

            <div className="flex items-center justify-between p-3 rounded-lg bg-[#0B0F17] border border-slate-800">
              <div className="flex items-center gap-3">
                <Activity className="w-5 h-5 text-cyan-400" />
                <span className="text-xs text-slate-400 font-medium">Vibration</span>
              </div>
              <span className="text-lg font-bold text-white">{readings.vibration ?? '--'} mm/s</span>
            </div>

            <div className="flex items-center justify-between p-3 rounded-lg bg-[#0B0F17] border border-slate-800">
              <div className="flex items-center gap-3">
                <Zap className="w-5 h-5 text-amber-400" />
                <span className="text-xs text-slate-400 font-medium">Load Current</span>
              </div>
              <span className="text-lg font-bold text-white">{readings.current ?? '--'} A</span>
            </div>

            <div className="flex items-center justify-between p-3 rounded-lg bg-[#0B0F17] border border-slate-800">
              <div className="flex items-center gap-3">
                <Zap className="w-5 h-5 text-violet-400" />
                <span className="text-xs text-slate-400 font-medium">Line Voltage</span>
              </div>
              <span className="text-lg font-bold text-white">{readings.voltage ?? '--'} V</span>
            </div>

            <div className="flex items-center justify-between p-3 rounded-lg bg-[#0B0F17] border border-slate-800">
              <div className="flex items-center gap-3">
                <Droplet className="w-5 h-5 text-purple-400" />
                <span className="text-xs text-slate-400 font-medium">Humidity</span>
              </div>
              <span className="text-lg font-bold text-white">{readings.humidity ?? '--'} %</span>
            </div>

            <div className="flex items-center justify-between p-3 rounded-lg bg-[#0B0F17] border border-slate-800">
              <div className="flex items-center gap-3">
                <Flame className="w-5 h-5 text-amber-400" />
                <span className="text-xs text-slate-400 font-medium">Thermal Stress Index</span>
              </div>
              <span className="text-lg font-bold text-white">
                {readings.thermal_stress_index ?? '--'} <span className="text-xs text-slate-400">{readings.thermal_stress_level || ''}</span>
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Streaming Status Bar */}
      {historyError && (
        <div role="alert" className="gridguard-card border-l-4 border-amber-500 p-3 text-xs text-amber-200">
          Telemetry history unavailable: {historyError}
        </div>
      )}
      <section
        className="gridguard-card p-5 space-y-3"
        aria-live="polite"
        data-testid="live-transformer-incident"
      >
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-sm font-bold uppercase tracking-wider text-slate-300">
            Latest Layer 3 Incident
          </h3>
          {incident && (
            <span className="rounded-full border border-violet-500/40 bg-violet-500/10 px-2.5 py-1 text-xs font-semibold text-violet-200">
              {incident.status} · {incident.current_severity}
            </span>
          )}
        </div>
        {incidentError ? (
          <p role="alert" className="text-xs text-amber-200">{incidentError}</p>
        ) : incident ? (
          <div className="space-y-3 text-sm text-slate-300">
            <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div>
                <dt className="text-xs text-slate-500">Incident ID</dt>
                <dd data-testid="incident-id" className="break-all font-mono text-xs text-white">
                  {incident.incident_id}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Last updated</dt>
                <dd data-testid="incident-updated">{incident.last_updated || '--'}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Data quality</dt>
                <dd data-testid="incident-data-quality">
                  {incident.data_quality_status || 'NORMAL'}
                  {incident.data_quality_reason ? ` · ${incident.data_quality_reason}` : ''}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Source events</dt>
                <dd>{incident.source_events?.length || 0}</dd>
              </div>
            </dl>
            {incident.source_events?.map((source) => (
              <div
                key={`${source.source_layer}-${source.source_event_id || source.rule_id}-${source.source_timestamp}`}
                className="rounded-lg border border-slate-800 bg-[#0B0F17] p-3"
                data-testid="incident-source-event"
              >
                <p className="text-xs text-slate-400">
                  {source.source_layer} · {source.source_status} · {source.source_timestamp}
                </p>
                <details className="mt-2">
                  <summary className="cursor-pointer text-xs font-semibold text-violet-200">
                    Persisted source snapshot
                  </summary>
                  <pre
                    data-testid="incident-snapshot"
                    className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-words text-[11px] text-slate-300"
                  >
                    {JSON.stringify(source.snapshot || {}, null, 2)}
                  </pre>
                </details>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-500">
            No persisted Transformer incident is available for this device.
          </p>
        )}
      </section>
      <div className="gridguard-card p-4 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs">
        <div className="flex items-center gap-2">
          <Radio className="w-4 h-4 text-emerald-400 animate-pulse" />
          <span className="text-slate-400">Data Source:</span>
          <span className="font-bold text-emerald-400 flex items-center gap-1.5">
            API Snapshot
          </span>
        </div>
        <div className="text-slate-400 font-medium">
          Last Updated: <span className="text-white">{readings.last_updated}</span>
        </div>
      </div>
    </div>
  );
}
