// Typed calls to the FastAPI server. In development Vite proxies /api to :8080.
import type { PhoneRole, EvalSummary, Rq3Row, Rq4ModelRow, Rq5RunRow, Rq5StreamRow, Explanation, Question, Rpe, Run, RunDetail, RunNotes, RunTiming, UploadEvent } from "./types";

import { API_BASE, STATIC } from "./config";

/** Static copy: the saved files mirror the API paths, /api/runs/<id> -> /data/runs/<id>.json. */
const url = (path: string, ext = ".json") => (STATIC ? `${path.replace(/^\/api/, "/data")}${ext}` : `${API_BASE}${path}`);

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url(path), init);
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail ?? body?.error ?? (res.statusText || `HTTP ${res.status}`);
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return body as T;
}

const json = (method: string, data: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});

export const api = {
  runs: () => request<Run[]>("/api/runs"),
  run: (id: string) => request<RunDetail>(`/api/runs/${id}`),
  summary: () => request<EvalSummary>("/api/eval/summary"),
  uploads: () => request<UploadEvent[]>("/api/eval/uploads"),
  runTimings: () => request<RunTiming[]>("/api/eval/runs"),
  rq3: () => request<Rq3Row[]>("/api/eval/tables/rq3_runs"),
  rq4: () => request<Rq4ModelRow[]>("/api/eval/tables/rq4_models"),
  rq5: () => request<Rq5RunRow[]>("/api/eval/tables/rq5_runs"),
  rq5streams: () => request<Rq5StreamRow[]>("/api/eval/tables/rq5_streams"),
  questions: () => request<Question[]>("/api/questions"),
  createRun: () => request<{ run_id: string }>("/api/runs", { method: "POST" }),
  setNotes: (id: string, notes: RunNotes) => request<RunNotes>(`/api/runs/${id}/notes`, json("PUT", notes)),
  setRpe: (id: string, rpe: { rpe: number; duration_min: number | null; note: string | null }) =>
    request<Rpe>(`/api/runs/${id}/rpe`, json("PUT", rpe)),
  uploadHr: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ ok: boolean }>(`/api/runs/${id}/hr`, { method: "POST", body: form });
  },
  uploadPhone: (id: string, role: PhoneRole, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ ok: boolean; replaced: string[] }>(`/api/runs/${id}/phones/${role}`, { method: "POST", body: form });
  },
  setMount: (fileId: string, mount: "foot" | "shin") =>
    request<{ ok: boolean }>(`/api/files/${fileId}/mount`, json("PATCH", { mount })),
  moveFile: (fileId: string, runId: string) =>
    request<{ run_id: string }>(`/api/files/${fileId}`, json("PATCH", { run_id: runId })),
  reprocess: (id: string) => request<{ ok: boolean }>(`/api/runs/${id}/process`, { method: "POST" }),
  explain: (id: string, questionId: string) =>
    request<Explanation>(`/api/runs/${id}/explanations`, json("POST", { question_id: questionId })),
  rate: (expId: string, usefulness: number, accurate: boolean | null) =>
    request(`/api/explanations/${expId}`, json("PATCH", { usefulness, accurate })),
};

/** Link to a CSV export of an evaluation table (the browser downloads it). */
export const csvUrl = (table: string) =>
  STATIC ? url(`/api/eval/tables/${table}`, ".csv") : `${API_BASE}/api/eval/tables/${table}.csv`;
