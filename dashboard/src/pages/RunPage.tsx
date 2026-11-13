import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import Assistant from "../components/Assistant";
import FilesPanel from "../components/FilesPanel";
import MetricCards from "../components/MetricCards";
import RpeForm from "../components/RpeForm";
import SeriesChart from "../components/SeriesChart";
import { SectionHeader, StatusBadge } from "../components/ui";
import { fmtDate, fmtDuration } from "../format";
import type { RunDetail } from "../types";

export default function RunPage() {
  const { runId = "" } = useParams();
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.run(runId).then(setDetail).catch((e: Error) => setError(e.message));
  }, [runId]);

  useEffect(load, [load]);

  // While the pipeline is working, poll every 2 s.
  const status = detail?.run.status;
  useEffect(() => {
    if (status !== "received" && status !== "processing") return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [status, load]);

  if (error) return <section className="wrap page"><div className="banner"><span className="mono">Error</span>{error}</div></section>;
  if (!detail) return <section className="wrap page"><p className="muted">Loading…</p></section>;

  const { run, analysis } = detail;
  const a = analysis?.analysis;
  const steps = a?.run && "steps_detected" in a.run ? (a.run as { steps_detected?: Record<string, number> }).steps_detected : undefined;

  return (
    <div className="wrap page stack" style={{ gap: 48 }}>
      <header className="stack" style={{ gap: 16 }}>
        <Link to="/runs" className="mono subtle" style={{ textDecoration: "none" }}>← Run log</Link>
        <div className="run-head">
          <div className="stack-sm">
            <span className="eyebrow mono">Session</span>
            <h1>{fmtDate(run.started_at ?? run.created_at)}</h1>
            <div className="row">
              <StatusBadge status={run.status} />
              <span className="chip">{fmtDuration(a?.run?.duration_s)}</span>
              {run.pods.map((p) => <span key={p} className="chip">{p}</span>)}
              {steps && <span className="chip">{Object.values(steps).reduce((x, y) => x + y, 0).toLocaleString("en-GB")} steps</span>}
              {run.rpe && <span className="chip">RPE {run.rpe.rpe}</span>}
            </div>
          </div>
          {run.upload_to_processed_s !== undefined && (
            <p className="mono subtle">Processed {fmtDuration(run.upload_to_processed_s)} after upload</p>
          )}
        </div>
        {analysis?.source === "fixture" && (
          <div className="banner"><span className="badge badge--soon">Example data</span>
            <span className="small">The pipeline is not connected yet, so these numbers are invented placeholders.</span></div>
        )}
        {run.error && <div className="banner"><span className="badge badge--bad">Pipeline error</span><span className="small mono">{run.error}</span></div>}
      </header>

      {a?.metrics && (
        <section aria-labelledby="metrics-title">
          <SectionHeader eyebrow="Metrics" title="Early vs late in the run" id="metrics-title">
            {a.segments && "rule" in a.segments ? String((a.segments as { rule?: string }).rule) : "Each metric compares the early and late segments at matched pace."}
          </SectionHeader>
          <MetricCards metrics={a.metrics} />
        </section>
      )}

      {a?.series && a.series.length > 0 && (
        <section aria-labelledby="charts-title" className="stack">
          <SectionHeader eyebrow="Over time" title="How it moved through the run" id="charts-title" />
          <div className="grid-2">
            {a.series.map((s, i) => (
              <div key={s.id} style={i === 0 && a.series!.length % 2 === 1 ? { gridColumn: "1 / -1" } : undefined}>
                <SeriesChart series={s} segments={a.segments} />
              </div>
            ))}
          </div>
        </section>
      )}

      <section aria-label="Explanation and effort" className="run-split">
        <Assistant key={run.id} runId={run.id} hasAnalysis={!!analysis} history={detail.explanations} onChange={load} />
        <div className="stack">
          <RpeForm runId={run.id} current={run.rpe}
            defaultMinutes={a?.run?.duration_s ? Math.round(a.run.duration_s / 60) : null} onSaved={load} />
          {a?.quality?.notes && a.quality.notes.length > 0 && (
            <div className="card card--well stack-sm">
              <span className="eyebrow mono">Data quality</span>
              <ul style={{ margin: 0, paddingLeft: 18 }} className="small">{a.quality.notes.map((n) => <li key={n}>{n}</li>)}</ul>
            </div>
          )}
        </div>
      </section>

      <FilesPanel detail={detail} onChange={load} />
    </div>
  );
}
