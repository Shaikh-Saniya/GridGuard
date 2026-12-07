export type MotorSource = 'LIVE' | 'SIMULATION' | 'DUMMY' | 'RECORDED' | 'REPLAY';
export type MotorStateName = 'OFF' | 'STARTING' | 'RUNNING' | 'COOLING' | 'SENSOR_ERROR';

export interface MotorValiditySensor {
  ok: boolean;
  reason: string;
  detail?: string;
}

export interface MotorReadingRecord {
  id: string;
  motor_id: string;
  device_id?: string | null;
  run_id: string;
  source: MotorSource;
  ts: string;
  t_amb: number | null;
  humidity: number | null;
  t_motor: number | null;
  current_mA: number | null;
  voltage_V: number | null;
  power_W: number | null;
  vibration_count: number | null;
  pwm_setting: number | null;
  motor_state: string | null;
  sensor_ok: boolean;
  reason_code: string | null;
  validity_status: Record<string, MotorValiditySensor> | null;
  raw_value?: Record<string, unknown> | null;
  label?: string | null;
}

export interface MotorFeatureRecord {
  id?: string;
  motor_id?: string;
  source?: MotorSource;
  run_id?: string;
  ts: string;
  t_amb: number | null;
  t_motor: number | null;
  humidity: number | null;
  current_mA: number | null;
  voltage_V: number | null;
  power_W: number | null;
  power_source: string | null;
  vibration_rate_per_min: number | null;
  delta_t: number | null;
  rise_rate_c_per_min: number | null;
  tau_s: number | null;
  cycle_count_abnormal: number;
  degree_minutes_window: number;
  degree_minutes_lifetime: number;
  expected_temp_C: number | null;
  residual_K: number | null;
  ewma_residual_K: number | null;
  cusum_pos: number | null;
  cusum_neg: number | null;
  cold_start: boolean;
}

export interface MotorRuleStatusRecord {
  id?: string;
  rule_id: string;
  status: 'OK' | 'TRIGGERED' | 'SKIPPED' | 'UNAVAILABLE';
  level: 'Normal' | 'Warning' | 'Critical' | null;
  raw_level?: string | null;
  value: number | null;
  threshold: number | null;
  reason: string;
  reason_code: string;
  requires: string[];
  ts?: string;
  source?: MotorSource;
}

export interface MotorHealthRecord {
  id?: string;
  ts?: string;
  score: number;
  band: 'Healthy' | 'Good' | 'Degraded' | 'Poor' | 'Critical';
  status: 'OK' | 'PROVISIONAL' | 'PROTECTIVE_TRIP';
  provisional: boolean;
  highest_active_severity: string | null;
  breakdown_json?: Record<string, { weight: number; warning_deduction?: number; critical_deduction?: number; level: string | null; deduction: number; applied?: boolean; suppressed_by_r2?: boolean }>;
  breakdown?: Record<string, { weight: number; warning_deduction?: number; critical_deduction?: number; level: string | null; deduction: number; applied?: boolean; suppressed_by_r2?: boolean }>;
  explanation?: string;
  disclaimer?: string;
}

export interface MotorAlertRecord {
  id: string;
  motor_id: string;
  source: MotorSource;
  ts: string;
  alert_kind: string;
  rule_id: string | null;
  reason_code: string;
  reason: string;
  status: 'ACTIVE' | 'CLEARED';
  severity: 'WARNING' | 'CRITICAL';
  hit_count: number;
  last_seen_ts: string;
  cleared_ts: string | null;
  auto_cleared: boolean;
  acknowledged: boolean;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  hit_history?: Array<{
    event_ts: string;
    severity: string;
    reason_code: string;
    source: string;
    run_id: string | null;
    evidence: Record<string, unknown>;
  }>;
}

export interface MotorRunRecord {
  id: string;
  run_id: string;
  original_run_id: string | null;
  motor_id: string;
  source: MotorSource;
  started_at: string;
  ended_at: string | null;
  scenario: string | null;
  speed_multiplier: number;
  status: string;
}

export interface MotorDeviceStatus {
  device_id: string;
  motor_id: string;
  name: string;
  status: 'ONLINE' | 'DEGRADED' | 'OFFLINE';
  connected: boolean;
  firmware_version: string | null;
  hardware_profile: string;
  ina219_safe_for_profile: boolean;
  last_seen_ts: string | null;
  last_successful_ingest_ts: string | null;
  seconds_since_last_seen: number | null;
  heartbeat_timeout_s: number;
  wifi_rssi: number | null;
  uptime_s: number | null;
  ip_address: string | null;
  sensor_health: Record<string, { ok: boolean; reason: string; last_checked?: string }>;
  total_ingests: number;
  rejected_ingests: number;
  auth_configured: boolean;
}

export interface MotorSimulationScenarioMeta {
  scenario: string;
  description: string;
  expected_rules: string[];
  default_params: Record<string, number>;
  synthetic: boolean;
}

export interface MotorRuntimeStateRecord {
  motor_id: string;
  source: MotorSource;
  last_ts: string | null;
  motor_state: MotorStateName;
  cycle_count_abnormal: number;
  degree_minutes_window: number;
  degree_minutes_lifetime: number;
  protective_trip_latched: boolean;
  protective_trip_rule: string | null;
  protective_clear_since: string | null;
  casing_trip_count: number;
  current_trip_count: number;
  calibration_status: string;
}

export interface MotorProtectiveTripRecord {
  id: string;
  motor_id: string;
  source: MotorSource;
  run_id: string | null;
  trip_rule: string;
  reason: string;
  trigger_value: number | null;
  threshold: number | null;
  latched_at: string;
  active: boolean;
  acknowledged: boolean;
  acknowledged_at: string | null;
  reset_at: string | null;
}

export interface MotorStateTransitionRecord {
  id: string;
  ts: string;
  from_state: string;
  to_state: string;
  reason: string;
}

export interface MotorOverviewData {
  motor_id: string;
  source: MotorSource;
  effective_status: string;
  online: boolean;
  motor_state: MotorStateName;
  protective_trip_latched: boolean;
  protective_trip_rule: string | null;
  latest_reading: MotorReadingRecord | null;
  latest_feature: MotorFeatureRecord | null;
  latest_health: MotorHealthRecord | null;
  active_alerts: MotorAlertRecord[];
  recent_alerts: MotorAlertRecord[];
  rules: MotorRuleStatusRecord[];
  devices: MotorDeviceStatus[];
  active_simulations: Array<Record<string, any>>;
  active_replays: Array<Record<string, any>>;
  heartbeat_timeout_s: number;
  server_time_utc: string;
}
