export function formatMotorNumber(value, decimals = 3) {
  if (value == null || value === '' || !Number.isFinite(Number(value))) return 'Unavailable';
  return Number(value).toFixed(decimals);
}

export function getMotorSensorDisplay(reading, field) {
  if (!reading) return { value: 'Unavailable', status: 'No reading' };

  const value = reading[field.field];
  const decimals = field.decimals ?? 3;
  const displayStatus = reading.display_values?.[field.field] || 'LIVE';

  return {
    value: `${formatMotorNumber(value, decimals)} ${field.unit}`,
    status: displayStatus,
  };
}

export function hasCompleteMotorValidity(reading) {
  const validity = reading?.validity;
  if (!validity || typeof validity !== 'object') return false;

  const checks = Object.values(validity).flatMap((sensor) => {
    const channels = sensor?.channels;
    return channels && typeof channels === 'object'
      ? Object.values(channels)
      : [sensor];
  });

  return checks.length > 0 && checks.every((check) => check?.ok === true);
}

export function isMotorHealthUsable(reading, status, expectedSource) {
  const health = reading?.health;
  const score = Number(health?.score);
  const validScore = status === 'live'
    && reading?.source === expectedSource
    && health?.score != null
    && Number.isFinite(score)
    && score >= 0
    && score <= 100;
  if (!validScore) return false;
  if (health?.status === 'TRIPPED' || health?.status === 'PROTECTIVE_TRIP') return true;
  return health?.provisional !== true
    && health?.status !== 'PROVISIONAL'
    && hasCompleteMotorValidity(reading);
}

export function getMotorAnomalyStatus(reading, rules) {
  if (!reading || rules.length === 0) return 'Unavailable';
  if (rules.some((rule) => rule.status === 'TRIGGERED')) return 'Detected';
  if (rules.some((rule) => rule.status === 'UNAVAILABLE')) return 'Unavailable';
  return 'None reported';
}
