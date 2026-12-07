export type PlaybackSpeed = '1x' | '2x' | '5x' | '10x' | 'Fast';
export type ReplayStatus = 'idle' | 'running' | 'paused' | 'stopped' | 'completed' | 'error';
export type AlertSource = 'RULE_BASED' | 'AI_BASED' | 'COMBINED';
export type Severity = 'NORMAL' | 'WARNING' | 'HIGH' | 'CRITICAL';

export interface ScenarioMeta {
  case_id: string;
  filename: string;
  name: string;
  category: string;
  source_type: 'prepared' | 'generated';
  data_origin: string;
  data_label: string;
  description: string;
  parameters_modified: string[];
  modification_method?: string;
  expected_purpose?: string;
  observation_count: number;
  valid_windows: number;
  start_timestamp: string;
  end_timestamp: string;
  stats: Record<string, { min: number; mean: number; max: number }>;
  csv_path: string;
  validated: boolean;
}

export interface ObservationRecord {
  step_index: number;
  timestamp: string;
  ambient: number;
  current: number;
  voltage: number;
  expected_temperature: number | null;
  temperature_deviation: number | null;
}

export interface RuleEvent {
  case_id: string;
  rule: string;
  rule_label?: string;
  severity: Severity;
  first_hit: string;
  confirm: string;
  end: string | null;
  duration_minutes: number;
  open: boolean;
  peak_value: number;
  closed_reason?: string;
}

export interface ActiveRuleItem {
  rule: string;
  rule_label: string;
  severity: Severity;
  value: number;
  on_threshold: number;
  off_threshold: number;
  hold_steps_elapsed: number;
  recovery_hits: number;
  event: RuleEvent;
}

export interface Layer1StepOutput {
  valid: boolean;
  timestamp?: string;
  gap_reset: boolean;
  active_rules: ActiveRuleItem[];
  pending_rules?: Array<{ rule: string; pending_hits: number; required_hits: number }>;
  newly_confirmed: RuleEvent[];
  newly_recovered: RuleEvent[];
  highest_severity: Severity;
  has_active_rule: boolean;
}

export interface Layer2ScoreRecord {
  case_id: string;
  window_start: string;
  window_end: string;
  segment: string;
  reconstruction_error: number;
  threshold: number;
  is_anomaly: boolean;
  dominant_signal: string;
  temperature_error: number;
  current_error: number;
  voltage_error: number;
}

export interface Layer2StepOutput {
  status: 'insufficient_history' | 'normal' | 'anomaly';
  model_ready: boolean;
  valid_observation_count: number;
  required_observations: number;
  message?: string;
  window_start: string | null;
  window_end: string | null;
  reconstruction_error: number | null;
  threshold: number;
  threshold_ratio?: number;
  is_anomaly: boolean | null;
  dominant_signal: string | null;
  temperature_error: number | null;
  current_error: number | null;
  voltage_error: number | null;
  temperature_deviation: number | null;
  expected_temperature: number | null;
  seasonal_baseline_supported?: boolean;
}

export interface CombinedAlertEvent {
  case_id: string;
  event_id: string;
  source: AlertSource;
  severity: Severity;
  start: string;
  confirm: string;
  end: string | null;
  duration_minutes: number;
  open: boolean;
  rules_triggered: string[];
  max_reconstruction_error: number | null;
  dominant_signal: string | null;
  closed_reason?: string;
}

export interface Layer3StepOutput {
  valid: boolean;
  timestamp?: string;
  gap_reset: boolean;
  ai_hysteresis_active: boolean;
  active_alert: CombinedAlertEvent | null;
  newly_opened: CombinedAlertEvent | null;
  newly_closed: CombinedAlertEvent | null;
  current_source: string;
  current_severity: Severity;
}

export interface ReplaySummary {
  session_id: string;
  case_id: string;
  scenario_name: string;
  total_observations: number;
  processed_observations: number;
  valid_windows_evaluated: number;
  layer1_rule_events: number;
  layer2_anomalies: number;
  frozen_threshold: number;
  max_reconstruction_error: number | null;
  mean_reconstruction_error: number | null;
  top_anomalous_signal: string | null;
  layer3_total_alerts: number;
  layer3_rule_only: number;
  layer3_ai_only: number;
  layer3_combined: number;
}

export interface ReplayState {
  session_id: string | null;
  case_id: string | null;
  scenario_name: string | null;
  source_type: string | null;
  data_label: string;
  status: ReplayStatus;
  speed: PlaybackSpeed;
  total_observations: number;
  processed_observations: number;
  valid_observations: number;
  required_observations: number;
  progress_pct: number;
  current_timestamp: string | null;
  model_ready: boolean;
  ai_readiness_message: string;
  latest_observation: ObservationRecord | null;
  latest_layer1: Layer1StepOutput | null;
  latest_layer2: Layer2StepOutput | null;
  latest_layer3: Layer3StepOutput | null;
  counts: {
    layer1_events: number;
    layer1_active: number;
    layer2_windows: number;
    layer2_anomalies: number;
    layer3_alerts: number;
    layer3_rule_only: number;
    layer3_ai_only: number;
    layer3_combined: number;
  };
  layer1_events: RuleEvent[];
  layer3_alerts: CombinedAlertEvent[];
  observations_history?: ObservationRecord[];
  layer2_scores?: Layer2ScoreRecord[];
  summary: ReplaySummary | null;
  error_message: string | null;
}

export interface SystemConfigPayload {
  layer1: Record<
    string,
    {
      enabled: boolean;
      on_threshold: number;
      off_threshold: number;
      persistence_steps: number;
      min_hold_steps: number;
      recovery_steps: number;
      severity: string;
      direction: string;
    }
  >;
  layer3: {
    tau_on: number;
    tau_off: number;
    n_enter: number;
    n_exit: number;
    min_hold_steps: number;
    merge_gap_steps: number;
    allow_rule_only: boolean;
    allow_ai_only: boolean;
    escalate_combined_severity: boolean;
  };
  replay: {
    default_speed: PlaybackSpeed;
    base_interval_seconds: number;
  };
  frozen_model: {
    architecture: string;
    window_size: number;
    interval_minutes: number;
    features: string[];
    threshold: number;
    mutable: boolean;
    note: string;
  };
}
