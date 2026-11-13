import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { SectionHeader, Stat, StatusBadge } from "../components/ui";
import { fmtDay, fmtTime } from "../format";
import type { Run } from "../types";

export default function RunsList() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    api.runs().then(setRuns).catch((e: Error) => setError(e.message));
  }, []);

  const rated = runs?.filter((r) => r.rpe) ?? [];
  const load = rated.reduce((sum, r) => sum + (r.rpe?.session_load ?? 0), 0);

  return (
    <section className="wrap page">
      <SectionHeader eyebrow="Run log" title="Every session, as it came off the pods.">
        Each run groups the left pod, the right pod and the heart-rate file. Open a run for its metrics, charts and explanation.
      </SectionHeader>

      {runs && (
        <div className="stats" style={{ marginBottom: 32 }}>
          <Stat accent value={runs.length} label="Runs recorded" />
          <Stat value={runs.filter((r) => r.status === "processed").length} label="Processed" />
          <Stat value={rated.length} label="Effort rated" />
          <Stat value={load || "–"} label="Total session load" sub="RPE × minutes" />
        </div>
      )}

      {error && <div className="banner"><span className="mono">Error</span> Could not load runs: {error}. Is the server running on :8080?</div>}
      {!runs && !error && <p className="muted">Loading…</p>}

      {runs && (
        <div className="table-wrap">
          {runs.length === 0 ? (
            <div className="empty stack-sm">
              <p className="card-title">No runs yet</p>
              <p className="muted">Hold the pod's Boot button on home Wi-Fi to sync, or upload a file with the recipe in docs/contracts/upload.md.</p>
            </div>
          ) : (
            <table className="log">
              <caption className="sr-only">All recorded runs</caption>
              <thead>
                <tr>
                  <th className="mono">Date</th>
                  <th className="mono">Start</th>
                  <th className="mono">Pods</th>
                  <th className="mono">Heart rate</th>
                  <th className="mono">Status</th>
                  <th className="mono num">RPE</th>
                  <th className="mono num">Load</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id} className="clickable" onClick={() => navigate(`/runs/${r.id}`)}>
                    <td><Link to={`/runs/${r.id}`} onClick={(e) => e.stopPropagation()}><strong>{fmtDay(r.started_at ?? r.created_at)}</strong></Link></td>
                    <td className="mono">{r.started_at ? fmtTime(r.started_at) : <span className="subtle">no clock</span>}</td>
                    <td className="mono">{r.pods.join(" + ") || "–"}</td>
                    <td className="mono">{r.hr_files ? "Yes" : <span className="subtle">No</span>}</td>
                    <td><StatusBadge status={r.status} /></td>
                    <td className="num mono">{r.rpe ? r.rpe.rpe : "–"}</td>
                    <td className="num mono">{r.rpe?.session_load ?? "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
