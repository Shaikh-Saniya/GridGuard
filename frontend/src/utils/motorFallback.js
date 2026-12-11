/**
 * Shared Motor UI fallback & No-Blank Policy helper.
 * Demo fallbacks never overwrite live values, never insert into DB history,
 * and are always clearly labelled DEMO.
 */

export const DEMO_HEALTH_FALLBACK = {
  score: 92.0,
  band: 'Healthy',
  status: 'DEMO HEALTH',
  provisional: false,
  highest_active_severity: null,
  is_demo: true,
};

export const DEMO_RULES_FALLBACK = [
  { rule_id: 'R1', status: 'DEMO RULE', level: 'Normal', value: 25.0, threshold: 38.0, reason: 'DEMO RULE · ambient within limits', reason_code: 'DEMO' },
  { rule_id: 'R2', status: 'DEMO RULE', level: 'Normal', value: 0.0, threshold: 80.0, reason: 'DEMO RULE · load within limits', reason_code: 'DEMO' },
  { rule_id: 'R3', status: 'DEMO RULE', level: 'Normal', value: 0.0, threshold: 2.0, reason: 'DEMO RULE · rise rate nominal', reason_code: 'DEMO' },
  { rule_id: 'R4', status: 'DEMO RULE', level: 'Normal', value: 0.0, threshold: 10.0, reason: 'DEMO RULE · thermal residual nominal', reason_code: 'DEMO' },
  { rule_id: 'R5', status: 'DEMO RULE', level: 'Normal', value: 1.5, threshold: 1.0, reason: 'DEMO RULE · cooling nominal', reason_code: 'DEMO' },
  { rule_id: 'R6', status: 'DEMO RULE', level: 'Normal', value: 0, threshold: 2, reason: 'DEMO RULE · 0 abnormal cycles', reason_code: 'DEMO' },
  { rule_id: 'R7', status: 'DEMO RULE', level: 'Normal', value: 0.0, threshold: 100.0, reason: 'DEMO RULE · cumulative stress nominal', reason_code: 'DEMO' },
];

export const DEMO_HEALTH_TREND = [
  { time: 'DEMO -4m', score: 94.0, status: 'DEMO', provisional: false },
  { time: 'DEMO -3m', score: 93.5, status: 'DEMO', provisional: false },
  { time: 'DEMO -2m', score: 93.0, status: 'DEMO', provisional: false },
  { time: 'DEMO -1m', score: 92.5, status: 'DEMO', provisional: false },
  { time: 'DEMO now', score: 92.0, status: 'DEMO', provisional: false },
];

export const DEMO_TELEMETRY_TREND = [
  { time: 'DEMO -4m', ambient: 25.0, motor: 28.0 },
  { time: 'DEMO -3m', ambient: 25.1, motor: 28.3 },
  { time: 'DEMO -2m', ambient: 25.0, motor: 28.5 },
  { time: 'DEMO -1m', ambient: 25.2, motor: 28.8 },
  { time: 'DEMO now', ambient: 25.0, motor: 29.0 },
];

export function formatMotorHealthScore(reading) {
  if (!reading || reading.is_demo) {
    return { text: `${DEMO_HEALTH_FALLBACK.score.toFixed(1)} / 100`, label: 'DEMO HEALTH', isDemo: true };
  }
  const score = reading.health?.score;
  if (score === null || score === undefined || !Number.isFinite(Number(score))) {
    return { text: 'Not reliable', label: 'MONITORING UNAVAILABLE', isDemo: false };
  }
  const band = reading.health?.band || reading.health?.category || 'UNKNOWN';
  return {
    text: `${Number(score).toFixed(2)} / 100`,
    label: band,
    isDemo: false,
  };
}

export function formatMotorEngineStatus(reading, connectionStatus) {
  if (!reading || reading.is_demo) {
    return { text: 'DEMO', tone: 'gray', isDemo: true };
  }
  const engineStatus = reading.motor_engine?.status || reading.status;
  if (!engineStatus) {
    return { text: connectionStatus === 'reconnecting' ? 'RECONNECTING' : 'CALCULATING', tone: 'gray', isDemo: false };
  }
  if (engineStatus === 'MONITORING_UNAVAILABLE') {
    return { text: 'MONITORING UNAVAILABLE', tone: 'gray', isDemo: false };
  }
  if (engineStatus === 'TRIPPED') {
    return { text: 'TRIPPED', tone: 'red', isDemo: false };
  }
  if (engineStatus === 'CRITICAL') {
    return { text: 'CRITICAL', tone: 'red', isDemo: false };
  }
  if (engineStatus === 'ANOMALY') {
    return { text: 'ANOMALY', tone: 'amber', isDemo: false };
  }
  return { text: engineStatus, tone: 'green', isDemo: false };
}

export function formatMotorRuleDisplay(rule) {
  if (!rule) {
    return { status: 'WARMING_UP', level: '—', reason: 'Awaiting evaluation' };
  }
  if (rule.status === 'UNAVAILABLE' || rule.reason_code === 'INVALID_INPUT') {
    const isWarmup = /history|coverage|warming/i.test(rule.reason || '');
    return {
      status: isWarmup ? 'WARMING_UP' : 'SENSOR UNAVAILABLE',
      level: rule.level || '—',
      reason: rule.reason || (isWarmup ? 'WARMING_UP' : 'SENSOR UNAVAILABLE'),
    };
  }
  return {
    status: rule.status || 'OK',
    level: rule.level || 'Normal',
    reason: rule.reason || 'Within limits',
  };
}
