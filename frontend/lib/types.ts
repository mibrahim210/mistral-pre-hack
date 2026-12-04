export interface HealthSettings {
  context_s: number;
  horizon_s: number;
  step_s: number;
  threshold_dbhz: number;
  ttl_s: number;
  model: string;
  forecast_consecutive: number;
  signal_loss_s: number;
  clear_sats_fraction: number;
  capture_cn0_margin_db: number;
  capture_max_sats: number;
  capture_min_s: number;
}

export interface Health {
  ok: boolean;
  clickhouse: boolean | string;
  agent_mode: string;
  drone_mode: string;
  langfuse: boolean;
  langfuse_trace_url: string | null;
  operator_token_configured: boolean;
  allowed_actions: string[];
  settings: HealthSettings;
}

export interface ScenarioInfo {
  scenario_id: string;
  attack_type: string;
  split: string;
  window_start: string;
  window_end: string;
  drift_start?: string | null;
  note: string;
  data_start: string;
  data_end: string;
  rows: number;
}

export interface TelemetryPoint {
  run_id?: string;
  ts: string;
  avg_cn0: number | null;
  min_cn0: number | null;
  cn0_std: number | null;
  sat_count: number | null;
  no_obs: number;
  gap: number;
}

export interface ForecastData {
  run_id?: string;
  forecast_id?: string;
  cutoff: string;
  skipped: boolean;
  missing?: number;
  latency_ms?: number;
  threshold?: number;
  horizon_s?: number;
  q10_min?: number;
  q50_last?: number;
  targets?: string[];
  q10?: number[];
  q50?: number[];
  q90?: number[];
}

export interface RunSummary {
  run_id: string;
  scenario_id: string;
  speed: number;
  status: string;
  cutoff: string | null;
  replay_start: string;
  replay_end: string;
  window_start: string | null;
  drift_start?: string | null;
  alert_active: boolean;
  episode: number;
  capture_suspected: boolean;
  baseline_cn0: number | null;
  baseline_sats: number | null;
  forecasts_made?: number;
  forecasts_skipped?: number;
  latest_forecast: ForecastData | null;
  latest_obs: TelemetryPoint | null;
}

export interface ProposalEvidence {
  run_id?: string;
  scenario_id?: string;
  episode?: number;
  trigger?: string;
  evidence_cutoff?: string;
  forecast?: ForecastData | null;
  latest_observation?: TelemetryPoint | null;
  last_60s?: {
    cn0_mean_60s: number | null;
    cn0_std_mean_60s: number | null;
    sats_min_60s: number | null;
    no_obs_s_60s: number | null;
  };
  baseline?: {
    cn0: number | null;
    sats: number | null;
  };
  capture_suspected?: boolean;
  threshold_dbhz?: number;
}

export interface Proposal {
  id: string;
  run_id: string;
  vehicle_id: string;
  episode: number;
  origin: string;
  parent_id: string | null;
  action: string;
  state: string;
  created_wall: number;
  ttl_s: number;
  expires_wall: number;
  evidence: ProposalEvidence;
  rationale: string | null;
  suggested_type: string | null;
  type_confidence: number | null;
  trace_id: string | null;
  decided_by: string | null;
  decided_wall: number | null;
  updated_wall: number;
}

export interface ActionEvent {
  run_id: string;
  proposal_id: string;
  event: string;
  actor: string;
  wall_ts: string;
  recorded_ts: string | null;
  trace_id: string;
  detail: Record<string, unknown> | string;
}

export interface DroneState {
  sitl_ok?: boolean;
  mode?: string | null;
  armed?: boolean;
  relative_alt_m?: number | null;
  heading_deg?: number | null;
  rc3_override?: boolean;
  glitch_m?: number;
  disturbance_active?: boolean;
  disturbance_error?: string | null;
  true_ned?: [number, number, number] | null;
  reported_ned?: [number, number, number] | null;
  separation_m?: number | null;
  scene?: {
    corridor_a?: [number, number, number] | null;
    corridor_b?: [number, number, number] | null;
    ew_center?: [number, number, number] | null;
    ew_radius_m?: number | null;
    hover_ned?: [number, number, number] | null;
    first_boot_home_ned?: [number, number, number] | null;
  } | null;
  simulated?: boolean;
  error?: string;
}

export interface TrailPoint {
  true_ned: [number, number, number];
  reported_ned: [number, number, number] | null;
}

export interface FrameMeta {
  ts: number;
  width: number;
  height: number;
  fov_deg: number;
  camera: {
    position: [number, number, number];
    orientation: [number, number, number, number];
  };
  points: {
    true: [number, number, number] | null;
    reported: [number, number, number] | null;
    ew_center: [number, number, number] | null;
    ew_radius_m: number | null;
    corridor_a: [number, number, number] | null;
    corridor_b: [number, number, number] | null;
  };
  separation_m: number | null;
  relative_alt_m: number | null;
  heading_deg?: number | null;
  disturbance_active: boolean;
}

export interface AgentNote {
  run_id: string;
  ts_wall: number;
  error?: string;
  decision?: {
    action: string;
    rationale?: string;
    suggested_type?: string;
    type_confidence?: number;
  };
  trace_id?: string;
}

export interface AlertEpisodeState {
  run_id: string;
  episode: number;
  recorded_ts: string | null;
  raised_wall_ms: number;
  cleared: boolean;
}

export interface BacktestRow {
  run_id: string;
  scenario: string;
  split: string;
  profile: string;
  model: string;
  context_s: number;
  horizon_s: number;
  step_s: number;
  threshold: number;
  made: number;
  skipped: number;
  first_alert: string;
  crossing: string;
  lead_s: number;
  false_alerts: number;
  episodes: number;
  episodes_true: number;
  episodes_false: number;
  precision: number;
  coverage: number;
  mae_q50: number;
  mae_naive: number;
  latency_ms_median: number;
}

export interface BacktestResponse {
  frozen_before_holdout: {
    model: string;
    context_s: number;
    horizon_s: number;
    step_s: number;
    threshold_dbhz: number;
    alert_rule: string;
    watch_note: string;
  };
  notes: string[];
  rows: BacktestRow[];
}

export interface BacktestSeriesPoint {
  t: string;
  cn0: number | null;
  sats: number | null;
  no_obs: number;
}

export interface RunListRow {
  run_id: string;
  scenario_id: string;
  speed: number;
  replay_start: string;
  replay_end: string;
  started_wall: string;
  settings: string | Record<string, unknown>;
}

export interface RunRecord {
  run: RunListRow;
  settings: HealthSettings | null;
  run_config: {
    settings: HealthSettings;
    drone_mode: string;
    agent_mode: string;
    timestral_model: string;
    allowed_actions: string[];
  } | null;
  forecast_summary: {
    count: number;
    median_latency_ms: number | null;
  };
  events: ActionEvent[];
  proposals: Proposal[];
  generated_wall: number;
  trace_url: string | null;
  provenance: {
    real: string;
    simulated: string;
    drone_mode: string | null;
    agent_mode: string | null;
  };
}
