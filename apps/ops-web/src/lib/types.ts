/** Shapes returned by services/metrics under /ops/v1. Nullable fields stay null when there is no data. */

export type Source = "prometheus" | "loki" | "tempo" | "event_store" | "medlog" | "openbao" | "glitchtip" | "api";
export type Envelope<T> = { source: Source; updated_at: string; data: T };
export type RangeName = "day" | "week" | "month" | "6m";

export type Point = { t: string; value: number };
export type BandPoint = {
  t: string;
  value: number | null;
  expected: number | null;
  lower: number | null;
  upper: number | null;
  outlier: boolean;
};
export type ForecastPt = { t: string; value: number; lower: number; upper: number };
export type HistBin = { lower: number; upper: number | null; count: number };
export type Hist = { bins: HistBin[]; p50: number | null; p95: number | null; p99: number | null };

export type Overview = {
  range: RangeName;
  start: string;
  end: string;
  step_s: number;
  completed: { now: number | null; usual: number | null; target: number | null };
  departments: string[];
  by_department: Array<{ department: string; count: number; previous: number | null }>;
  active_sessions: number | null;
  intakes: BandPoint[];
  forecast: ForecastPt[];
  sessions_by_mode: Array<{ t: string } & Record<string, number | string>>;
  turn_latency_heatmap: Array<{ day: string; hour: number; p95_ms: number }>;
  question_time: Hist;
};

export type OpsEvent = {
  at: string;
  event: string;
  level: "info" | "warning" | "alarm";
  text_tr: string | null;
  department: string | null;
  service: string | null;
  ref: Record<string, string>;
};

export type MonitorState = "ok" | "warning" | "alarm" | "unknown";
export type Monitor = {
  id: string;
  name: string;
  kind: "slo" | "alert";
  threshold: string;
  value: number | null;
  state: MonitorState;
  summary?: string | null;
  severity?: string | null;
  series: Point[];
};

export type SloRow = {
  id: string;
  service: string;
  slo: string;
  objective: number;
  value: number | null;
  error_budget_left: number | null;
  burn_rate_1h: number | null;
  burn_rate_6h: number | null;
  state: MonitorState;
};
export type Slo = {
  range: RangeName;
  focal: (SloRow & { series: Point[]; forecast: ForecastPt[] }) | null;
  focal_id: string;
  slos: SloRow[];
  stt_rtf: { p50: number | null; p95: number | null; target_max: number; series: Point[] };
  lanes: Array<{ lane: string; p95_ms: number | null; budget_ms: number | null; series: Point[] }>;
  ranker_fallback: { rate: number | null; series: Point[]; by_reason: Array<{ reason: string; count: number }> };
  slow_traces: Array<{ trace_id: string; root: string | null; service: string | null; duration_ms: number | null; start: string | null }>;
};

export type Load = {
  range: RangeName;
  completion: Array<{ department: string; mode: string; count: number; median_s: number | null; p90_s: number | null }>;
};
export type Funnel = {
  range: RangeName;
  steps: Array<{ step: string; count: number }>;
  by_department: Array<{ department: string; opened: number; approved: number | null; completion_rate: number | null }>;
  finish_early: number | null;
};
export type Fatigue = {
  range: RangeName;
  per_turn: Array<{ turn: number; fatigue_mean: number; n: number }>;
  finish_early: { rate: number; count: number; sessions: number } | null;
  where: Array<{ dimension: string; key: string; count: number; rate: number }>;
  value_per_minute: Array<{ dimension: string; key: string; value: number; usual: number | null }>;
};

export type Safety = {
  range: RangeName;
  red_events_today: Array<{ session_id: string; at: string; department?: string; rule_id?: string; time_to_staff_alert_ms?: number }>;
  under_triage: Array<{ session_id: string; at: string; rules_level: string; ek4_grade: string; department?: string }>;
  agreement: Array<{ rules_level: string; ek4_grade: string; count: number }>;
  red_flag_coverage: { by_department: Array<{ department: string; coverage: number | null }>; gate_passed: boolean | null; target: number };
  build: {
    build_id: string | null;
    commit: string | null;
    deployed_at: string | null;
    properties: Array<{ id: string; status: "pass" | "fail" | "unknown"; run_url: string | null }>;
  } | null;
};

export type Medlog = {
  range: RangeName;
  lanes: Array<{ lane: string; calls: number; schema_valid_rate: number | null; outcomes: Array<{ outcome: string; count: number }> }>;
  patient_confirmations: { total: number | null; rates: Record<string, number | null> };
  record: Record<string, unknown> | null;
};

export type PipelineStage = { stage: string; status: string; at: string | null };
export type Pack = {
  pack_id: string;
  department: string;
  version: string;
  hash: string;
  signer: string;
  canary_percent: number;
  state: string;
  pipeline: PipelineStage[];
};
export type PackDiff = {
  from_version?: string;
  to_version?: string;
  changes?: Array<{ path: string; kind: "added" | "removed" | "changed"; before: string | null; after: string | null }>;
};

export type Voice = {
  range: RangeName;
  clips: { coverage: number | null; requests: number | null; hash_mismatches: number | null };
  stt_latency: Hist;
  stt_confidence: Hist;
  hb_c10: { eval_id?: string; model?: string; wer?: number; threshold_wer?: number; passed?: boolean; at?: string } | null;
  build_jobs: Array<{
    job_id: string;
    status: string;
    started_at: string | null;
    finished_at: string | null;
    clips: number | null;
    egress_deny_proof: { checked_at: string; denied: boolean; probe_host: string; evidence_ref: string } | null;
  }>;
};

/** When a stats group was last reset (a four-eyes baseline; raw events are never deleted). */
export type StatsReset = { reset_at: string; requested_by: string; approved_by: string | null } | null;
export type StatsGroup = "models" | "gpu" | "voice" | "funnel";
export type StatsResets = Partial<Record<StatsGroup, StatsReset>>;

export type UsageWindow = "1h" | "24h" | "7d";
export type LaneUsage = { calls: number | null; errors: number | null; p95_ms: number | null };
export type ModelLane = {
  lane: string;
  provider: string | null;
  /** Host only (or "managed:lambda"); never a URL with credentials. */
  endpoint_host: string | null;
  model: string | null;
  timeout_ms: number | null;
  enabled: boolean | null;
  /** "config": registered by inference from its configuration; "override": changed from the panel. */
  source: "config" | "override" | null;
  status: "ok" | "errors" | "idle" | "disabled" | null;
  last_used_at: string | null;
  usage: Record<UsageWindow, LaneUsage>;
};
export type ModelLines = { lines: ModelLane[]; reset: StatsReset };

export type GpuWindow = { days: string[]; start: string; end: string };
export type GpuPolicy = {
  schedule: GpuWindow[];
  idle_minutes: number | null;
  daily_cost_cap_usd: number | null;
  updated_by: string | null;
  updated_at: string | null;
};
export type GpuState = "cold" | "launching" | "loading" | "ready" | "draining";
export type Gpu = {
  status: {
    state: GpuState | null;
    since: string | null;
    instance_type: string | null;
    region: string | null;
    hourly_cents: number | null;
    last_used_at: string | null;
    idle_terminate_at: string | null;
    schedule?: string | null;
    schedule_source?: string | null;
    idle_minutes?: number | null;
    daily_cost_cap_cents?: number | null;
    cost_cap_reached?: boolean | null;
  } | null;
  today_hours: number | null;
  today_cost_usd: number | null;
  week_hours?: number | null;
  week_cost_usd?: number | null;
  total_hours?: number | null;
  total_cost_usd?: number | null;
  usd_per_hour?: number | null;
  policy?: GpuPolicy | null;
  reset?: StatsReset;
  degraded_today: number | null;
};

export type ElevenLabs = {
  subscription: {
    tier: string | null;
    status: string | null;
    character_count: number | null;
    character_limit: number | null;
    next_reset_at: string | null;
  } | null;
  subscription_error: string | null;
  by_day: Array<{ day: string; characters: number; clips: number; errors: number }>;
  total_characters: number | null;
  total_clips: number | null;
  days: number | null;
  reset: StatsReset;
};

export type ProviderKey = {
  provider: string;
  set: boolean;
  version: number | null;
  updated_at: string | null;
  fingerprint: string | null;
  set_by: { requested_by: string; approved_by: string | null; at: string } | null;
  error: string | null;
};
export type Secrets = { providers: ProviderKey[] };

export type Account = {
  account_id: string;
  username: string | null;
  roles: string[];
  last_login_at: string | null;
  disabled: boolean;
  inactivity_disable_at: string | null;
};
export type Access = { realms: Array<{ realm: string; accounts: Account[] }>; inactivity_days: number | null };

export type PendingAction = {
  action_id: string;
  kind: string;
  target: string;
  summary_tr?: string | null;
  requested_by: string;
  requested_by_name?: string | null;
  requested_authenticator?: string | null;
  requested_at: string;
  expires_at: string;
};

/** /ops/v1/research (services/api research_corpus): counts and per-record metadata; never a name or session. */
export type ResearchItem = {
  research_id: string;
  created_at: string;
  language: string;
  department: string | null;
  terms_version: string | null;
  status: "complete" | "building";
  anonymisation: { version: string | null; text_redactions: Record<string, number> | null; voice: string | null };
  audio_clips: number;
  passage: boolean;
  retention_due: string | null;
};
export type ResearchError = { code: string; research_id?: string; records?: number; active_consents?: number };
export type Research = {
  research_available: boolean;
  ethics_approval_ref_set: boolean;
  retention_days: number | null;
  /** Most records one batch download may hold (services/api research_batch_max_records). */
  batch_max_records?: number;
  active_consents: number;
  totals: { records: number; with_audio: number; with_passage: number };
  by_day: Array<{ day: string; count: number }>;
  by_language: Array<{ language: string; count: number }>;
  by_department: Array<{ department: string | null; count: number }>;
  items: ResearchItem[];
  errors: ResearchError[];
};
export type ResearchTranscript = {
  research_id: string;
  language: string;
  narrative: string[];
  free_text_answers: Record<string, string>;
  summary_text: string | null;
};

export type ComponentState = "ok" | "warning" | "error" | "unknown";
export type HealthComponent = {
  id: string;
  name_tr: string;
  state: ComponentState;
  reason_tr: string;
  since: string | null;
  /** False when the state did not change inside the observed window: "at least since". */
  since_exact: boolean;
  action_tr: string;
  alerts: string[];
};
export type Health = {
  window_start: string;
  counts: Record<ComponentState, number>;
  components: HealthComponent[];
};

export type FiringAlert = {
  name: string;
  state: "firing" | "pending";
  severity: string | null;
  component: string | null;
  since: string | null;
  text_tr: string;
  action_tr: string | null;
  labels: Record<string, string>;
};
export type Alerts = { alerts: FiringAlert[] };

export type ErrorIssue = {
  id: string;
  title: string;
  culprit: string | null;
  count: number;
  first_seen: string | null;
  last_seen: string | null;
  level: string;
  service: string | null;
  release: string | null;
  link: string | null;
};
export type Errors = { configured: boolean; issues: ErrorIssue[]; link: string | null };

export type TsPanel = "api_latency" | "error_rate" | "sessions";
export type TsRange = "1h" | "24h" | "7d";
export type TimeSeriesData = {
  panel: TsPanel;
  range: TsRange;
  start: string;
  end: string;
  step_s: number;
  unit: "ms" | "ratio" | "count";
  series: Array<{ key: string; label_tr: string; points: Point[] }>;
};
