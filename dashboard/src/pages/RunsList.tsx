import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { fmtDate } from "../format";
import type { Run } from "../types";

export default function RunsList() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.runs().then(setRuns).catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <p className="error">Could not load runs: {error}. Is the server running on :8080?</p>;
  if (!runs) return <p className="muted">Loading…</p>;

  return (
    <section>
      <h1>Runs</h1>
      {runs.length === 0 ? (
        <p className="muted">No runs yet. Hold the pod's Boot button on home Wi-Fi to sync.</p>
      ) : (
        <ul className="run-list">
          {runs.map((r) => (
            <li key={r.id}>
              <Link to={`/runs/${r.id}`} className="run-row">
                <span className="run-date">{fmtDate(r.started_at ?? r.created_at)}</span>
                <span className="muted">
                  {r.pods.join(" + ") || "no pod files"}
                  {r.hr_files ? " · HR" : ""}
                  {r.started_at ? "" : " · no clock"}
                </span>
                <span className={`status status-${r.status}`}>{r.status}</span>
                <span className="rpe">{r.rpe ? `RPE ${r.rpe.rpe}` : "RPE –"}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
