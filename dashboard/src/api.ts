// Typed calls to the FastAPI server. In development Vite proxies /api to :8080.
import type { Explanation, Rpe, Run, RunDetail } from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail ?? body?.error ?? res.statusText;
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
  setRpe: (id: string, rpe: { rpe: number; duration_min: number | null; note: string | null }) =>
    request<Rpe>(`/api/runs/${id}/rpe`, json("PUT", rpe)),
  uploadHr: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ ok: boolean }>(`/api/runs/${id}/hr`, { method: "POST", body: form });
  },
  moveFile: (fileId: string, runId: string) =>
    request<{ run_id: string }>(`/api/files/${fileId}`, json("PATCH", { run_id: runId })),
  reprocess: (id: string) => request<{ ok: boolean }>(`/api/runs/${id}/process`, { method: "POST" }),
  explain: (id: string) => request<Explanation>(`/api/runs/${id}/explanations`, { method: "POST" }),
  rate: (expId: string, usefulness: number, accurate: boolean | null) =>
    request(`/api/explanations/${expId}`, json("PATCH", { usefulness, accurate })),
};
