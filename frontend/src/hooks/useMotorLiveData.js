import { useEffect, useState } from 'react';
import { motorApi } from '../services/motor_api';
import { parseMotorTimestamp } from '../utils/motorTime';

const STALE_AFTER_MS = 180000;
const RETRY_DELAYS_MS = [1000, 2000, 4000, 8000, 16000, 30000];
const connections = new Map();

function snapshot(connection) {
  return {
    reading: connection.reading,
    status: connection.status,
    lastUpdatedAt: connection.lastUpdatedAt,
    pendingUpdate: Boolean(connection.pendingReading),
  };
}

function notify(connection) {
  const current = snapshot(connection);
  connection.listeners.forEach((listener) => listener(current));
}

function clearTimer(timer) {
  if (timer !== null) window.clearTimeout(timer);
}

const SENSOR_FIELDS = {
  t_amb: { raw: 't_amb', initial: 25.0 },
  humidity: { raw: 'humidity', initial: 50.0 },
  t_motor: { raw: 't_motor', initial: 25.0 },
  current_mA: { raw: 'current_mA', initial: 0.0 },
  voltage_V: { raw: 'voltage_V', initial: 0.0 },
  power_W_derived: { raw: 'power_W', initial: 0.0 },
  vibration_count: { raw: 'vibration_count', initial: 0 },
};

function numericValue(value) {
  return value !== null && value !== '' && Number.isFinite(Number(value));
}

function retainNumericSensorValues(connection, reading) {
  const values = { ...(reading.display_values || {}) };
  for (const [field, { raw, initial }] of Object.entries(SENSOR_FIELDS)) {
    let value = reading[field];
    let origin = reading.is_demo ? 'DEMO' : 'LIVE';
    const retained = reading.raw_value?.sensor_sources?.[raw] === 'RETAINED';
    if (retained) {
      value = reading.raw_value?.evaluation_values?.[raw];
      origin = 'RETAINED';
    } else if (reading.is_demo || !numericValue(value)) {
      value = reading.raw_value?.[raw];
      origin = reading.is_demo ? 'DEMO' : 'LIVE';
    }
    if (numericValue(value)) {
      connection.lastNumericValues[field] = Number(value);
    } else if (numericValue(connection.lastNumericValues[field])) {
      value = connection.lastNumericValues[field];
      origin = 'RETAINED';
    } else {
      value = initial;
      origin = 'DEMO';
    }
    values[field] = origin;
    reading[field] = Number(value);
  }
  reading.display_values = values;
  return reading;
}

function websocketUrl(motorId, source) {
  const backendUrl = (import.meta.env.VITE_BACKEND_URL || window.location.origin)
    .replace(/^http/, 'ws')
    .replace(/\/+$/, '');
  return `${backendUrl}/ws/motor?motor_id=${encodeURIComponent(motorId)}&source=${encodeURIComponent(source)}`;
}

function commitPendingReading(connection) {
  if (!connection.pendingReading) return;
  connection.reading = connection.pendingReading;
  connection.pendingReading = null;
  connection.lastUpdatedAt = new Date().toISOString();
  const elapsedSinceHttpReceipt = Number.isFinite(connection.reading.http_received_at)
    ? Math.max(0, performance.now() - connection.reading.http_received_at)
    : 0;
  connection.receivedAt = Date.now() - elapsedSinceHttpReceipt;
  connection.ageAtReceipt = Number(connection.reading.age_s) || 0;
  connection.status = connection.source === 'LIVE'
    && connection.ageAtReceipt >= (Number(connection.reading.stale_after_s) || STALE_AFTER_MS / 1000)
    ? 'stale' : 'live';
  notify(connection);
}

async function loadSnapshot(connection, commit = false) {
  if (connection.snapshotLoading || connection.closed) return;
  connection.snapshotLoading = true;
  try {
    const latest = await motorApi.getLatest(connection.motorId, connection.source);
    if (connection.closed) return;
    if (!latest?.reading) {
      if (!connection.reading) {
        connection.status = 'unavailable';
        notify(connection);
      }
      return;
    }

    const stored = latest.reading;
    if (stored.motor_id !== connection.motorId || stored.source !== connection.source) {
      console.error('Ignoring Motor snapshot for a different motor or source', {
        expected_motor_id: connection.motorId,
        expected_source: connection.source,
        received_motor_id: stored.motor_id,
        received_source: stored.source,
      });
      return;
    }
    const runtime = latest.runtime;
    const protectiveTrip = {
      latched: Boolean(runtime?.protective_trip_latched),
      rule: runtime?.protective_trip_rule ?? null,
      reason: null,
      clear_since: runtime?.protective_clear_since ?? null,
    };
    const snapshotReading = {
      reading_id: stored.id,
      motor_id: stored.motor_id,
      source: stored.source,
      accepted: true,
      timestamp: stored.ts,
      t_amb: stored.t_amb,
      humidity: stored.humidity,
      t_motor: stored.t_motor,
      current_mA: stored.current_mA,
      voltage_V: stored.voltage_V,
      vibration_count: stored.vibration_count,
      power_W_derived: stored.power_W,
      raw_value: stored.raw_value,
      validity: stored.validity_status || {},
      state: stored.motor_state,
      features: latest.feature,
      rules: latest.rules || [],
      health: latest.health,
      data_quality: latest.data_quality,
      alarm: protectiveTrip.latched,
      protective_trip: protectiveTrip,
      motor_engine: latest.motor_engine || stored.raw_value?.motor_engine || {},
      active_alerts: latest.active_alerts ?? 0,
      trip_active: Boolean(latest.trip_active || protectiveTrip.latched),
      evaluation_complete: Boolean(latest.evaluation_complete),
      interval_s: latest.interval_s,
      stale_after_s: latest.stale_after_s,
      age_s: latest.age_s,
      http_received_at: latest.http_received_at,
    };

    stageReading(connection, snapshotReading);
    if (commit) commitPendingReading(connection);
  } catch (error) {
    console.error('Could not load persisted Motor reading', error);
  } finally {
    connection.snapshotLoading = false;
  }
}

function stageReading(connection, reading) {
  const incomingTime = parseMotorTimestamp(reading.timestamp)?.getTime() ?? 0;
  const currentTime = parseMotorTimestamp(
    connection.pendingReading?.timestamp || connection.reading?.timestamp,
  )?.getTime() ?? 0;
  if (incomingTime < currentTime) return;
  connection.pendingReading = retainNumericSensorValues(connection, reading);
}

function scheduleReconnect(connection) {
  if (connection.closed || connection.retryTimer !== null) return;
  const delay = RETRY_DELAYS_MS[Math.min(connection.retryCount, RETRY_DELAYS_MS.length - 1)];
  connection.retryCount += 1;
  connection.retryTimer = window.setTimeout(() => {
    connection.retryTimer = null;
    connect(connection);
  }, delay);
}

function connect(connection) {
  if (connection.closed || connection.socket || connection.retryTimer !== null) return;

  connection.status = connection.retryCount === 0 ? 'connecting' : 'reconnecting';
  notify(connection);
  let socket;
  try {
    socket = new WebSocket(websocketUrl(connection.motorId, connection.source));
  } catch (error) {
    console.error('Motor WebSocket connection failed', error);
    connection.status = 'reconnecting';
    notify(connection);
    scheduleReconnect(connection);
    return;
  }
  connection.socket = socket;

  socket.onopen = () => {
    if (connection.socket !== socket || connection.closed) return;
    loadSnapshot(connection, true);
    const staleAfter = Number(connection.reading?.stale_after_s) || STALE_AFTER_MS / 1000;
    const age = connection.ageAtReceipt + (Date.now() - connection.receivedAt) / 1000;
    connection.status = connection.reading?.timestamp
      ? connection.source === 'LIVE' && age >= staleAfter ? 'stale' : 'live'
      : 'connecting';
    notify(connection);
  };

  socket.onmessage = (event) => {
    if (connection.socket !== socket || connection.closed) return;
    try {
      const payload = JSON.parse(event.data);
      if (!payload || !payload.reading_id) return;
      if (payload.motor_id !== connection.motorId || payload.source !== connection.source) {
        console.error('Ignoring Motor message for a different motor or source', {
          expected_motor_id: connection.motorId,
          expected_source: connection.source,
          received_motor_id: payload.motor_id,
          received_source: payload.source,
        });
        return;
      }
      stageReading(connection, payload);
      if (connection.pendingReading) {
        connection.pendingReading.websocket_received_at = performance.now();
        commitPendingReading(connection);
      }
      connection.retryCount = 0;
      connection.status = 'live';
    } catch (error) {
      console.error('Invalid Motor WebSocket message', error);
    }
  };

  socket.onerror = (error) => {
    if (connection.socket !== socket || connection.closed) return;
    console.error('Motor WebSocket error', error);
    connection.status = 'reconnecting';
    notify(connection);
  };

  socket.onclose = (event) => {
    if (connection.socket === socket) connection.socket = null;
    if (connection.closed) return;
    if (event.code === 1000) {
      connection.status = 'stale';
      notify(connection);
      return;
    }
    connection.status = 'reconnecting';
    notify(connection);
    scheduleReconnect(connection);
  };
}

function getConnection(motorId, source) {
  const key = `${motorId}:${source}`;
  let connection = connections.get(key);
  if (!connection) {
    connection = {
      key,
      motorId,
      source,
      reading: null,
      pendingReading: null,
      lastNumericValues: {},
      status: 'connecting',
      listeners: new Set(),
      socket: null,
      retryTimer: null,
      disposeTimer: null,
      retryCount: 0,
      receivedAt: 0,
      ageAtReceipt: 0,
      lastUpdatedAt: null,
      snapshotLoading: false,
      closed: false,
    };
    connection.reading = {
      motor_id: motorId,
      source,
      timestamp: null,
      display_values: Object.fromEntries(
        Object.keys(SENSOR_FIELDS).map((field) => [field, 'DEMO']),
      ),
      is_demo: true,
      ...Object.fromEntries(
        Object.entries(SENSOR_FIELDS).map(([field, { initial }]) => [field, initial]),
      ),
    };
    connections.set(key, connection);
  }
  return connection;
}

export function resetConnectionOrdering(motorId, source) {
  const key = `${motorId}:${source}`;
  const connection = connections.get(key);
  if (connection) {
    connection.reading = {
      motor_id: motorId,
      source,
      timestamp: null,
      display_values: Object.fromEntries(
        Object.keys(SENSOR_FIELDS).map((field) => [field, 'DEMO']),
      ),
      is_demo: true,
      ...Object.fromEntries(
        Object.entries(SENSOR_FIELDS).map(([field, { initial }]) => [field, initial]),
      ),
    };
    connection.pendingReading = null;
    connection.lastNumericValues = {};
  }
}

function activateConnection(connection) {
  clearTimer(connection.disposeTimer);
  connection.disposeTimer = null;
  connection.closed = false;
}

export function pollDisconnectedConnections() {
  for (const connection of connections.values()) {
    if (
      !connection.closed
      && connection.listeners.size > 0
      && (!connection.socket || connection.socket.readyState === WebSocket.CLOSED)
    ) {
      loadSnapshot(connection, true);
    }
  }
}

export function updateStaleStatuses() {
  for (const connection of connections.values()) {
    if (connection.closed || connection.listeners.size === 0 || !connection.reading?.timestamp) continue;
    const staleAfter = Number(connection.reading.stale_after_s) || STALE_AFTER_MS / 1000;
    const age = (Number(connection.ageAtReceipt) || 0)
      + (Date.now() - (connection.receivedAt || Date.now())) / 1000;
    const nextStatus = connection.source !== 'LIVE'
      ? 'live'
      : age >= staleAfter ? 'stale' : 'live';
    if (connection.status !== nextStatus) {
      connection.status = nextStatus;
      notify(connection);
    }
  }
}

let pollTimer = null;
function ensurePollLoop() {
  if (pollTimer !== null) return;
  pollTimer = window.setInterval(() => {
    pollDisconnectedConnections();
    updateStaleStatuses();
  }, 8000);
}

export default function useMotorLive(motorId = 'motor-A', source = 'LIVE', enabled = true) {
  const connection = getConnection(motorId, source);
  const [current, setCurrent] = useState(() => snapshot(connection));

  useEffect(() => {
    if (!enabled) return undefined;
    activateConnection(connection);
    ensurePollLoop();
    const listener = (next) => setCurrent(next);
    connection.listeners.add(listener);
    listener(snapshot(connection));
    loadSnapshot(connection, true);
    connect(connection);
    return () => {
      connection.listeners.delete(listener);
      if (connection.listeners.size !== 0) return;
      connection.disposeTimer = window.setTimeout(() => {
        if (connection.listeners.size !== 0) return;
        connection.closed = true;
        clearTimer(connection.retryTimer);
        connection.retryTimer = null;
        if (connection.socket) {
          connection.socket.onclose = null;
          connection.socket.close(1000, 'No Motor subscribers');
          connection.socket = null;
        }
        connections.delete(connection.key);
      }, 0);
    };
  }, [connection, enabled]);

  return current;
}
