export function parseMotorTimestamp(value) {
  if (!value) return null;
  const timestamp = typeof value === 'string' && !/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)
    ? `${value}Z`
    : value;
  const parsed = new Date(timestamp);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function formatMotorTimestamp(value, options) {
  const parsed = parseMotorTimestamp(value);
  return parsed ? parsed.toLocaleString(undefined, options) : 'Unavailable';
}

export function isMotorTelemetryStale(value, now = Date.now(), maxAgeMs = 15000) {
  const parsed = parseMotorTimestamp(value);
  return !parsed || now <= 0 || now - parsed.getTime() > maxAgeMs;
}
