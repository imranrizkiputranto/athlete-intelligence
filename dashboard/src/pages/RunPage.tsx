import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import Explanations from "../components/Explanations";
import FilesPanel from "../components/FilesPanel";
import MetricCards from "../components/MetricCards";
import RpeForm from "../components/RpeForm";
import SeriesChart from "../components/SeriesChart";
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

  // While the Pipeline is working, poll every 2 s.
  const status = detail?.run.status;
  useEffect(() => {
    if (status !== "received" && status !== "processing") return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [status, load]);

  if (error) return <p className="error">{error}</p>;
  if (!detail) return <p className="muted">Loading…</p>;

  const { run, analysis } = detail;
  const a = analysis?.analysis;

  return (
    <section className="stack">
      <Link to="/" className="muted">← All runs</Link>
      <div>
        <h1>{fmtDate(run.started_at ?? run.created_at)}</h1>
        <p className="muted">
          {fmtDuration(a?.run?.duration_s)} · {run.pods.join(" + ") || "no pods"} ·{" "}
          <span className={`status status-${run.status}`}>{run.status}</span>
          {run.upload_to_processed_s !== undefined && ` · processed ${run.upload_to_processed_s.toFixed(1)} s after upload`}
        </p>
        {analysis?.source === "fixture" && (
          <p className="banner">Example data: the Pipeline is not connected yet, so these numbers are invented.</p>
        )}
        {run.error && <p className="error">Pipeline error: {run.error}</p>}
      </div>

      {a?.metrics && <MetricCards metrics={a.metrics} />}

      {a?.series?.map((s) => <SeriesChart key={s.id} series={s} segments={a.segments} />)}

      {a?.quality?.notes && a.quality.notes.length > 0 && (
        <div className="card">
          <h2>Data quality</h2>
          <ul>{a.quality.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </div>
      )}

      <div className="grid-2">
        <RpeForm runId={run.id} current={run.rpe} defaultMinutes={a?.run?.duration_s ? Math.round(a.run.duration_s / 60) : null} onSaved={load} />
        <Explanations runId={run.id} hasAnalysis={!!analysis} items={detail.explanations} onChange={load} />
      </div>

      <FilesPanel detail={detail} onChange={load} />
    </section>
  );
}
