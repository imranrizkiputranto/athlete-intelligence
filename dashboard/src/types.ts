// Shapes returned by the server (server/app/routes). Dates arrive as ISO strings.
// Analysis types follow docs/contracts/analysis-output.md (v0.1).

export type RunStatus = "received" | "processing" | "processed" | "failed" | "empty";

export interface Rpe {
  rpe: number;
  duration_min: number | null;
  note: string | null;
  session_load: number | null;
  entered_at: string;
}

export interface Run {
  id: string;
  created_at: string;
  started_at: string | null;
  status: RunStatus;
  pods: string[];
  rpe: Rpe | null;
  analysis_id: string | null;
  analysis_source?: string;
  error?: string | null;
  upload_to_processed_s?: number;
  processing_s?: number;
  hr_files?: number;
  run_notes?: RunNotes | null;
  analysis_contract?: string;
  processed_at?: string | null;
  summary?: CardSummary | null;
}

/** Run notes passed to the Pipeline (contract section 9). */
export interface SpeedStep {
  from_min: number;
  to_min: number;
  speed_kmh: number;
  incline_pct?: number | null;
  label?: string | null;
}

export interface RunNotes {
  session_type: string | null;
  surface: "treadmill" | "outdoor" | null;
  phone_position: string | null;
  speed_schedule: SpeedStep[] | null;
  notes: string | null;
}

/** What GET /api/runs adds per run for the feed cards (server routes/runs.py card_summary). */
export interface CardSummary {
  source?: string;
  legacy?: boolean;
  contract?: string;
  duration_min?: number | null;
  session?: string | null;
  headline?: Metric[];
  changes?: Metric[];
  top_finding?: Finding | null;
  findings_count?: number;
  caveats?: string[];
  spark?: { id: string; unit: string; values: number[] } | null;
}

export interface PodFile {
  id: string;
  pod_id: string;
  foot: string | null;
  original_name: string;
  stored_name: string;
  bytes: number;
  crc32: string;
  uploaded_at: string;
  header: { version?: number; start_unix?: number; firmware?: string };
}

/** Phone roles in a three-phone run (server/app/roles.py). Files from before 26 Nov have no role: HR phone. */
export type PhoneRole = "left" | "right" | "hr";

export interface HrFile {
  id: string;
  role?: PhoneRole;
  mount?: "foot" | "shin" | null;
  original_name: string;
  bytes: number;
  crc32?: string;
  uploaded_at: string;
}

export type MetricStatus = "ok" | "caveat" | "not_valid" | "not_computed";

/** Contract section 3: every number the dashboard or the LLM may use. */
export interface Metric {
  id: string;
  label: string;
  value: number | null;
  unit: string;
  n: number | null;
  ci95: [number, number] | null;
  status: MetricStatus;
  caveats: string[];
  method?: string;
  window?: [number, number];
}

export interface Finding {
  id: string;
  text: string;
  metric_ids: string[];
  kind: string;
  confidence: "high" | "moderate" | "low";
}

export interface Figure {
  t_s: number[];
  values: (number | null)[];
  unit: string;
}

export interface Segment {
  id: string;
  kind: "marker" | "warmup" | "steady" | "recovery" | "stop" | "cooldown" | "window" | string;
  label: string;
  t_start_s: number;
  t_end_s: number;
  duration_min?: number;
  pace_ref?: { type: string; value: number; unit: string; source?: string } | null;
}

export interface WindowInfo {
  label: string;
  segment?: string;
  segment_label?: string;
  t_start_s: number;
  t_end_s: number;
  description?: string;
}

export interface StreamQuality {
  samples?: number;
  duration_s?: number;
  measured_hz?: number;
  samples_kept_pct?: number | null;
  complete?: boolean | null;
  [key: string]: unknown;
}

export interface Analysis {
  contract?: string;
  run_id?: string;
  run?: {
    date_local?: string;
    start_utc?: string | null;
    duration_min?: number | null;
    duration_basis?: string;
    session?: { type?: string | null; surface?: string | null; speed_schedule?: SpeedStep[] | null };
    rpe?: number | null;
    session_load_au?: number | null;
    notes?: string | null;
  };
  sources?: { stream: string; device?: string; role?: string; position?: string; nominal_hz?: number }[];
  quality?: { streams?: Record<string, StreamQuality>; exclusions?: { step: string; seconds?: number }[]; caveats?: string[] };
  segments?: Segment[];
  segmentation?: {
    status?: string;
    windows?: { matched_by?: string; matched_value?: number; matched_unit?: string; early?: WindowInfo; late?: WindowInfo };
  };
  metrics?: Metric[];
  findings?: Finding[];
  llm_input?: Record<string, unknown> | null;
  figures?: Record<string, unknown>;
  caveats?: string[];
  stages?: Record<string, string>;
  [key: string]: unknown;
}

export interface AnalysisDoc {
  id: string;
  created_at: string;
  source: string;
  analysis: Analysis;
}

export interface NumberCheckItem {
  text: string;
  value: number;
  start: number;
  matched: boolean;
  rounded?: boolean;
  json_path: string | null;
}

export interface Explanation {
  id: string;
  created_at: string;
  question_id?: string;
  analysis_id?: string;
  prompt_version?: string;
  question?: string;
  model?: string;
  model_requested?: string;
  text?: string;
  error?: string;
  latency_ms?: number;
  cost_usd?: number;
  usage?: { prompt_tokens?: number; completion_tokens?: number };
  number_check?: { numbers: NumberCheckItem[]; total: number; unmatched: number; rounded?: number };
  pipeline_findings?: string[];
  rating?: { usefulness: number; accurate: boolean | null; comment: string | null } | null;
}

export interface RunDetail {
  run: Run;
  pod_files: PodFile[];
  hr_files: HrFile[];
  analysis: AnalysisDoc | null;
  explanations: Explanation[];
}

export interface Question {
  id: string;
  text: string;
}

export interface EvalSummary {
  runs: { total: number; processed: number; failed: number; median_upload_to_processed_s: number | null };
  uploads: {
    attempts: number; accepted: number; incomplete: number; rejected: number; success_rate: number | null;
    bytes_stored: number; median_kbps: number | null;
  };
  explanations: {
    total: number; failed: number; numbers_checked: number; numbers_unmatched: number;
    median_latency_ms: number | null; total_cost_usd: number; mean_usefulness: number | null; rated: number;
  };
  latest_run: {
    id: string; started_at: string | null; created_at: string; status: RunStatus; pods: string[];
    summary: CardSummary | null;
  } | null;
}

export interface UploadEvent {
  id: string;
  kind: "pod" | "hr" | "phone";
  role?: PhoneRole;
  received_at: string;
  pod_id?: string;
  file_name: string;
  bytes_received: number;
  duration_ms?: number;
  throughput_kbps?: number | null;
  status_code: number;
  result: "saved" | "duplicate" | "incomplete" | "rejected";
  error?: string | null;
  run_id?: string | null;
}

export interface RunTiming {
  id: string;
  created_at: string;
  status: RunStatus;
  pods: string[];
  processing_s?: number;
  upload_to_processed_s?: number;
  analysis_source?: string;
  error?: string | null;
}

// Evaluation tables (server/app/routes/evaluation.py), one row per run, call or upload.
export interface Rq3Row {
  run_id: string; analysis_source: string; date: string | null; session: string | null; rpe: number | null;
  duration_min: number | null; session_load_au: number | null;
  contact_late_vs_early_left_pct: number | null; contact_late_vs_early_right_pct: number | null;
  asymmetry_change_pp: number | null; hr_late_vs_early_bpm: number | null;
  hr_drift_steady_bpm_per_min: number | null; cadence_late_vs_early_pct: number | null;
  matched_by: string | null; movement_source: string;
}
export interface Rq4ModelRow {
  model: string; prompt_version: string; calls: number; failed: number; numbers: number; numbers_found: number;
  numbers_rounded: number; numbers_not_found: number; answers_all_found: number;
  median_latency_ms: number | null; total_cost_usd: number; rated: number; mean_usefulness: number | null;
}
/** One streamed phone recording (server rq5_streams, CTI-18). */
export interface Rq5StreamRow {
  stream_id: string; phone: string; status: string; run_id: string | null; run_status: string | null;
  first_received_at: string | null; last_received_at: string | null; span_s: number | null;
  batches: number | null; missing_messages: number | null; loss_pct: number | null; duplicates: number | null;
  out_of_order: number | null; samples: number | null; sensors: string | null;
  acc_rate_hz: number | null; acc_samples: number | null; acc_gaps: number | null; acc_gap_total_s: number | null;
  acc_longest_gap_s: number | null; acc_gap_pct_of_span: number | null;
  median_delay_s: number | null; max_delay_s: number | null; stream_end_to_processed_s: number | null;
  reason: string | null;
}

export interface Rq5RunRow {
  run_id: string; created_at: string; status: RunStatus; pods: string; analysis_source: string | null;
  processing_s: number | null; upload_to_processed_s: number | null; streams: number;
  samples_kept_min_pct: number | null; error: string | null;
}
