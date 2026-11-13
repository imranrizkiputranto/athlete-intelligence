// Shapes returned by the server (server/app/routes). Dates arrive as ISO strings.
// The analysis types follow the App fixture until docs/contracts/analysis-output.md exists.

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

export interface HrFile {
  id: string;
  original_name: string;
  bytes: number;
  uploaded_at: string;
}

export interface Metric {
  id: string;
  label: string;
  unit: string;
  value: number | null;
  early: number | null;
  late: number | null;
  change_pct: number | null;
}

export interface Series {
  id: string;
  label: string;
  unit: string;
  t_s: number[];
  values: Record<string, number[]>;
}

export interface Analysis {
  contract?: string;
  run?: { start_utc?: string; duration_s?: number; pods?: string[] };
  metrics?: Metric[];
  segments?: { early?: { start_s: number; end_s: number }; late?: { start_s: number; end_s: number } };
  quality?: { notes?: string[]; [key: string]: unknown };
  series?: Series[];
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
  json_path: string | null;
}

export interface Explanation {
  id: string;
  created_at: string;
  model?: string;
  model_requested?: string;
  text?: string;
  error?: string;
  latency_ms?: number;
  cost_usd?: number;
  usage?: { prompt_tokens?: number; completion_tokens?: number };
  number_check?: { numbers: NumberCheckItem[]; total: number; unmatched: number };
  rating?: { usefulness: number; accurate: boolean | null; comment: string | null } | null;
}

export interface RunDetail {
  run: Run;
  pod_files: PodFile[];
  hr_files: HrFile[];
  analysis: AnalysisDoc | null;
  explanations: Explanation[];
}
