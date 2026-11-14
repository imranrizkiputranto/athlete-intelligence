// Training: Strava-style feed. Left: athlete totals. Centre: one card per run. Right: sync health.
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { Icon, SectionHeader, Sparkline, StatusBadge } from "../components/ui";
import { caveatText, contactTimeTile, metricText, quantityLabel } from "../contract";
import { fmtClock, fmtDate, fmtDuration, fmtPct, fmtSpeed } from "../format";
import type { EvalSummary, Metric, Run } from "../types";

const timeOfDay = (iso: string | null) => {
  if (!iso) return "Run";
  const h = new Date(iso).getHours();
  return h < 5 ? "Night run" : h < 12 ? "Morning run" : h < 17 ? "Afternoon run" : h < 21 ? "Evening run" : "Night run";
};

function CardStat({ m, label }: { m?: Metric; label: string }) {
  return (
    <div className="stat" title={m?.status === "not_valid" ? m.caveats.map(caveatText).join(" ") : m?.label}>
      <span className="label">{label}</span>
      <span className="big">{metricText(m)}{m?.value != null && <span className="unit">{m.unit}</span>}</span>
    </div>
  );
}

function RunCard({ run }: { run: Run }) {
  const s = run.summary;
  const h = (id: string) => s?.headline?.find((m) => m.id === id);
  const sources = [run.pods.length ? run.pods.join(" + ") : null, run.hr_files ? "phone + HR" : null].filter(Boolean).join(" · ");
  return (
    <Link to={`/runs/${run.id}`} className="card card-link run-card">
      <div className="run-card-head">
        <span className="avatar" aria-hidden="true">IR</span>
        <div style={{ minWidth: 0 }}>
          <strong>Imran Rizki Putranto</strong>
          <p className="label">{fmtDate(run.started_at ?? run.created_at)} · {sources || "no data yet"}</p>
        </div>
        <span style={{ marginLeft: "auto" }}><StatusBadge status={run.status} /></span>
      </div>
      <div className="row between">
        <h3>{s?.session ?? timeOfDay(run.started_at)}</h3>
        <div className="row" style={{ gap: 8 }}>
          {s?.source === "fixture" && <span className="badge badge--soon">Example data</span>}
          {run.rpe && <span className="chip">RPE {run.rpe.rpe}</span>}
        </div>
      </div>
      <div className="statline" style={{ ["--cols" as string]: 4 }}>
        <div className="stat"><span className="label">Time</span><span className="big">{fmtClock(s?.duration_min != null ? s.duration_min * 60 : null)}</span></div>
        <CardStat m={h("cadence_spm.whole.both")} label="Cadence" />
        {(() => { const c = contactTimeTile(h); return (
          <div className="stat"><span className="label">Contact time</span><span className="big">{c.text}{c.unit && c.text !== "–" && c.text !== "n/a" && <span className="unit">{c.unit}</span>}</span></div>
        ); })()}
        <CardStat m={h("hr_mean_bpm.whole.both")} label="Heart rate" />
      </div>
      {s?.top_finding && <p className="small muted">{s.top_finding.text}{s.findings_count && s.findings_count > 1 ? ` (+${s.findings_count - 1} more)` : ""}</p>}
      {s?.spark ? (
        <div className="stack-sm" style={{ gap: 6 }}>
          <span className="label">{quantityLabel(s.spark.id)} over the run</span>
          <Sparkline values={s.spark.values} label={`${quantityLabel(s.spark.id)} over the run`} />
        </div>
      ) : (
        <p className="label">{s?.legacy ? "Old analysis format: re-analyse" : run.status === "processed" ? "No figures in this analysis" : run.status === "empty" ? "Add data on the Data tab" : "Waiting for the pipeline"}</p>
      )}
    </Link>
  );
}

export default function RunsList() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [summary, setSummary] = useState<EvalSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.runs().then(setRuns).catch((e: Error) => setError(e.message));
    api.summary().then(setSummary).catch(() => undefined);
  }, []);

  const rated = runs?.filter((r) => r.rpe) ?? [];
  const load = rated.reduce((sum, r) => sum + (r.rpe?.session_load ?? 0), 0);
  const avgRpe = rated.length ? (rated.reduce((s, r) => s + (r.rpe?.rpe ?? 0), 0) / rated.length).toFixed(1) : "–";
  const minutes = Math.round((runs ?? []).reduce((m, r) => m + (r.summary?.duration_min ?? 0), 0));
  const u = summary?.uploads;
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);

  async function newSession() {
    setCreating(true);
    try {
      const { run_id } = await api.createRun();
      navigate(`/runs/${run_id}?tab=data`);
    } catch (e) {
      setError((e as Error).message);
      setCreating(false);
    }
  }

  return (
    <section className="wrap page">
      <div className="row between" style={{ alignItems: "end" }}>
        <SectionHeader label="Training" title="Every session." dim="Straight off the pods." />
        <button type="button" className="btn btn--primary" style={{ marginBottom: 48 }} onClick={newSession} disabled={creating}>
          {creating ? "Creating…" : "New session"}
        </button>
      </div>

      {error && <div className="banner" style={{ marginBottom: 24 }}><span className="badge badge--bad">Error</span> Could not load runs: {error}. Is the server running on :8080?</div>}

      <div className="feed-layout">
        <aside className="side" aria-label="Totals">
          <div className="card profile">
            <div className="row">
              <span className="avatar" aria-hidden="true">IR</span>
              <div>
                <strong>Imran Rizki Putranto</strong>
                <p className="label">London · Pod 1 + Pod 2</p>
              </div>
            </div>
            <div className="mini-stats">
              <div className="stat"><span className="label">Runs</span><span className="big">{runs?.length ?? "–"}</span></div>
              <div className="stat"><span className="label">Minutes</span><span className="big">{runs ? minutes : "–"}</span></div>
              <div className="stat"><span className="label">Avg RPE</span><span className="big">{avgRpe}</span></div>
            </div>
            <div className="stat">
              <span className="label">Total session load</span>
              <span className="big">{load || "–"}<span className="unit">RPE × min</span></span>
            </div>
          </div>
        </aside>

        <div className="feed">
          {!runs && !error && <div className="card"><p className="muted">Loading…</p></div>}
          {runs?.length === 0 && (
            <div className="card empty">
              <h3 className="display" style={{ fontSize: 40 }}>No runs yet</h3>
              <p className="muted">Hold the pod's Boot button on home Wi-Fi to sync.</p>
            </div>
          )}
          {runs?.map((r) => <RunCard key={r.id} run={r} />)}
        </div>

        <aside className="side side--right" aria-label="Sync health">
          <div className="card health">
            <span className="label">Sync health</span>
            <span className="big">{fmtPct(u?.success_rate)}<span className="unit">accepted</span></span>
            <div className="health-row"><span className="muted">Uploads</span><span>{u ? `${u.accepted} of ${u.attempts}` : "–"}</span></div>
            <div className="health-row"><span className="muted">Rejected</span><span>{u?.rejected ?? "–"}</span></div>
            <div className="health-row"><span className="muted">Median speed</span><span>{fmtSpeed(u?.median_kbps)}</span></div>
            <div className="health-row"><span className="muted">Upload to result</span><span>{fmtDuration(summary?.runs.median_upload_to_processed_s)}</span></div>
            <Link to="/system" className="btn btn--sm">System log <Icon.arrowUpRight /></Link>
          </div>
          <div className="card card--well stack-sm">
            <span className="label">Before each run</span>
            <p className="small muted">Stand still for a few seconds, then three jumps. Repeat at the end. The jumps line up both pods and the heart rate.</p>
          </div>
        </aside>
      </div>
    </section>
  );
}
