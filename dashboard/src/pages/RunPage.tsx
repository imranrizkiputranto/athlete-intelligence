import { useCallback, useEffect, useState, type KeyboardEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import Assistant from "../components/Assistant";
import FilesPanel from "../components/FilesPanel";
import MetricCards from "../components/MetricCards";
import RpeForm from "../components/RpeForm";
import SeriesChart from "../components/SeriesChart";
import { StatusBadge } from "../components/ui";
import { fmtClock, fmtDate, fmtDuration, shortLabel } from "../format";
import type { RunDetail } from "../types";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "ask", label: "Ask" },
  { id: "effort", label: "Effort" },
  { id: "data", label: "Data" },
] as const;
type TabId = (typeof TABS)[number]["id"];

export default function RunPage() {
  const { runId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.id === params.get("tab"))?.id ?? "overview") as TabId;
  const setTab = (t: TabId) => setParams(t === "overview" ? {} : { tab: t }, { replace: true });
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

  // Arrow keys move between tabs (WAI-ARIA tabs pattern).
  function onTabKey(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const i = TABS.findIndex((t) => t.id === tab);
    const next = TABS[(i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length].id;
    setTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  }

  if (error) return <section className="wrap page"><div className="banner"><span className="badge badge--bad">Error</span>{error}</div></section>;
  if (!detail) return <section className="wrap page"><p className="muted">Loading…</p></section>;

  const { run, analysis } = detail;
  const a = analysis?.analysis;
  const ms = a?.metrics ?? [];
  const head = ["cadence", "contact_time", "contact_asymmetry", "heart_rate"].map((id) => ms.find((m) => m.id === id));
  const rule = a?.segments && "rule" in a.segments ? String((a.segments as { rule?: string }).rule) : null;

  return (
    <div className="wrap page stack" style={{ gap: 40 }}>
      <header className="run-hero">
        <Link to="/runs" className="label" style={{ textDecoration: "none" }}>← Training</Link>
        <div className="row between" style={{ alignItems: "end" }}>
          <div className="stack-sm">
            <span className="label">{fmtDate(run.started_at ?? run.created_at)}</span>
            <h1 className="display">Session<span className="dim">{run.pods.join(" + ") || "no pod files"}</span></h1>
          </div>
          <div className="row">
            <StatusBadge status={run.status} />
            {analysis?.source === "fixture" && <span className="badge badge--soon">Example data</span>}
            {run.rpe && <span className="chip">RPE {run.rpe.rpe}</span>}
          </div>
        </div>
        <div className="card statline" style={{ ["--cols" as string]: 5 }}>
          <div className="stat"><span className="label">Time</span><span className="big">{fmtClock(a?.run?.duration_s)}</span></div>
          {head.map((m, i) => (
            <div className="stat" key={m?.id ?? i}>
              <span className="label">{m ? shortLabel(m.label) : "–"}</span>
              <span className="big">{m?.value ?? "–"}{m && <span className="unit">{m.unit}</span>}</span>
            </div>
          ))}
        </div>
        {analysis?.source === "fixture" && (
          <p className="label">The pipeline is not connected yet, so these numbers are invented placeholders. Processed {fmtDuration(run.upload_to_processed_s)} after upload.</p>
        )}
        {run.error && <div className="banner"><span className="badge badge--bad">Pipeline error</span><span className="small mono">{run.error}</span></div>}
      </header>

      <div className="tabs" role="tablist" aria-label="Session sections" onKeyDown={onTabKey}>
        {TABS.map((t) => (
          <button key={t.id} id={`tab-${t.id}`} role="tab" type="button" aria-selected={tab === t.id}
            aria-controls={`panel-${t.id}`} tabIndex={tab === t.id ? 0 : -1} onClick={() => setTab(t.id)}>
            {t.label}{t.id === "ask" && detail.explanations.some((e) => e.text) ? ` · ${detail.explanations.filter((e) => e.text).length}` : ""}
          </button>
        ))}
      </div>

      <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`} className="stack fade-up" key={tab}>
        {tab === "overview" && (
          <>
            {ms.length > 0 ? (
              <>
                <div className="stack-sm">
                  <span className="label"><b>Early vs late</b>{rule ? ` · ${rule}` : ""}</span>
                  <MetricCards metrics={ms} />
                </div>
                {a?.series && a.series.length > 0 && (
                  <div className="charts">
                    {a.series.map((s) => <SeriesChart key={s.id} series={s} segments={a.segments} />)}
                  </div>
                )}
                {a?.quality?.notes && a.quality.notes.length > 0 && (
                  <div className="card card--well stack-sm">
                    <span className="label">Data quality</span>
                    <ul style={{ margin: 0, paddingLeft: 18 }} className="small muted">{a.quality.notes.map((n) => <li key={n}>{n}</li>)}</ul>
                  </div>
                )}
              </>
            ) : (
              <div className="card empty"><p className="muted">No analysis yet. It appears here as soon as the pipeline finishes.</p></div>
            )}
          </>
        )}

        {tab === "ask" && (
          <div className="split">
            <Assistant key={run.id} runId={run.id} hasAnalysis={!!analysis} history={detail.explanations} onChange={load} />
            <div className="card card--well stack-sm">
              <span className="label">How answers are checked</span>
              <p className="small muted">The model only sees this run's computed metrics, never raw sensor data. Every number in its reply is matched against them: highlighted numbers were found, dashed red ones were not.</p>
              <p className="small muted">Rate each answer from 1 to 5. Accuracy and usefulness feed research question 4.</p>
            </div>
          </div>
        )}

        {tab === "effort" && (
          <div className="split">
            <RpeForm runId={run.id} current={run.rpe} defaultMinutes={a?.run?.duration_s ? Math.round(a.run.duration_s / 60) : null} onSaved={load} />
            <div className="card card--well stack-sm">
              <span className="label">Why rate effort</span>
              <p className="small muted">Session RPE × minutes is a standard measure of training load. Research question 3 compares it with the objective fatigue markers: does the run that felt hardest also show the biggest late-run change?</p>
            </div>
          </div>
        )}

        {tab === "data" && <FilesPanel detail={detail} onChange={load} />}
      </section>
    </div>
  );
}
