import { useCallback, useEffect, useState, type KeyboardEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import Assistant from "../components/Assistant";
import FilesPanel from "../components/FilesPanel";
import { EarlyLate, Findings, MetricsTable } from "../components/MetricCards";
import RpeForm from "../components/RpeForm";
import RunNotesForm from "../components/RunNotesForm";
import SeriesChart from "../components/SeriesChart";
import { StatusBadge } from "../components/ui";
import { caveatText, chartGroups, contactTimeTile, isContract, metricMap, metricText } from "../contract";
import { fmtClock, fmtDate, fmtDuration } from "../format";
import type { Metric, RunDetail } from "../types";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "ask", label: "Ask" },
  { id: "effort", label: "Effort" },
  { id: "data", label: "Data" },
] as const;
type TabId = (typeof TABS)[number]["id"];

const HEAD: [string, string][] = [
  ["cadence_spm.whole.both", "Cadence"],
  ["hr_mean_bpm.whole.both", "Heart rate"],
  ["hr_drift_bpm_per_min.steady.both", "HR drift"],
];

function ContactStat({ get }: { get: (id: string) => Metric | undefined }) {
  const c = contactTimeTile(get);
  return (
    <div className="stat" title={c.m?.status === "not_valid" ? c.m.caveats.map(caveatText).join(" ") : c.m?.label}>
      <span className="label">Contact time</span>
      <span className="big">{c.text}{c.unit && c.text !== "–" && c.text !== "n/a" && <span className="unit">{c.unit}</span>}</span>
      {c.m?.status === "not_valid" && <span className="delta">not measured</span>}
    </div>
  );
}

function HeadStat({ m, label }: { m?: Metric; label: string }) {
  return (
    <div className="stat" title={m?.status === "not_valid" ? m.caveats.map(caveatText).join(" ") : m?.label}>
      <span className="label">{label}</span>
      <span className="big">{metricText(m)}{m?.value != null && <span className="unit">{m.unit}</span>}</span>
      {m?.status === "not_valid" && <span className="delta">not measured</span>}
    </div>
  );
}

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
  const ok = isContract(a);
  const ms = ok ? a?.metrics ?? [] : [];
  const byId = metricMap(ms);
  const win = a?.segmentation?.windows;
  const figWindows = (a?.figures?.windows ?? undefined) as { early?: [number, number]; late?: [number, number] } | undefined;
  const session = a?.run?.session?.type ?? run.run_notes?.session_type;
  const sources = (a?.sources ?? []).map((s) => s.stream.replace(/_/g, " "));

  return (
    <div className="wrap page stack" style={{ gap: 40 }}>
      <header className="run-hero">
        <Link to="/runs" className="label" style={{ textDecoration: "none" }}>← Training</Link>
        <div className="row between" style={{ alignItems: "end" }}>
          <div className="stack-sm">
            <span className="label">{fmtDate(run.started_at ?? run.created_at)}{a?.run?.session?.surface ? ` · ${a.run.session.surface}` : ""}</span>
            <h1 className="display">{session ?? "Session"}<span className="dim">{sources.join(" + ") || run.pods.join(" + ") || "no data yet"}</span></h1>
          </div>
          <div className="row">
            <StatusBadge status={run.status} />
            {analysis?.source === "fixture" && <span className="badge badge--soon">Example data</span>}
            {run.rpe && <span className="chip">RPE {run.rpe.rpe}</span>}
            {a?.run?.session_load_au != null && <span className="chip">Load {a.run.session_load_au} AU</span>}
          </div>
        </div>
        {ok && (
          <div className="card statline" style={{ ["--cols" as string]: 5 }}>
            <div className="stat"><span className="label">Time</span><span className="big">{fmtClock(a?.run?.duration_min != null ? a.run.duration_min * 60 : null)}</span></div>
            <HeadStat m={byId.get(HEAD[0][0])} label={HEAD[0][1]} />
            <ContactStat get={(id) => byId.get(id)} />
            {HEAD.slice(1).map(([id, label]) => <HeadStat key={id} m={byId.get(id)} label={label} />)}
          </div>
        )}
        <p className="label">
          {analysis ? `${analysis.source === "runpod" ? "Pipeline" : "Example"} analysis · ${a?.contract ?? "old format"}` : "Not analysed yet"}
          {run.upload_to_processed_s !== undefined ? ` · processed ${fmtDuration(run.upload_to_processed_s)} after the last upload` : ""}
        </p>
        {analysis && !ok && (
          <div className="banner"><span className="badge badge--bad">Old format</span>
            <span className="small">This analysis was made before the pipeline contract. Re-analyse it from the Data tab.</span></div>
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

      <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`} className="stack fade-up" key={tab} style={{ gap: 40 }}>
        {tab === "overview" && (ok ? (
          <>
            <div className="stack-sm">
              <span className="label"><b>Findings</b> · written by the pipeline from the metrics</span>
              <Findings findings={a?.findings ?? []} />
            </div>
            <div className="stack-sm">
              <span className="label">
                <b>Early vs late</b>
                {win?.matched_by && win.matched_by !== "none" ? ` · matched by ${win.matched_by}${win.matched_value != null ? ` (${win.matched_value} ${win.matched_unit ?? ""})` : ""}` : " · not pace-matched"}
              </span>
              {(win?.early?.description || win?.late?.description) && (
                <p className="small muted">Early: {win?.early?.description ?? "–"}. Late: {win?.late?.description ?? "–"}.</p>
              )}
              <EarlyLate metrics={ms} />
            </div>
            {chartGroups(a?.figures).length > 0 && (
              <div className="charts">
                {chartGroups(a?.figures).map((g) => (
                  <SeriesChart key={g.id} label={g.label} unit={g.unit} series={g.series} segments={a?.segments} windows={figWindows} />
                ))}
              </div>
            )}
            {(a?.caveats?.length ?? 0) > 0 && (
              <div className="card card--well stack-sm">
                <span className="label">Read with care</span>
                <ul style={{ margin: 0, paddingLeft: 18 }} className="small muted">
                  {a!.caveats!.map((c) => <li key={c}>{caveatText(c)}</li>)}
                </ul>
              </div>
            )}
          </>
        ) : (
          <div className="card empty"><p className="muted">{analysis ? "Re-analyse this run to see it in the current format." : "No analysis yet. Add the data on the Data tab; it appears here when the pipeline finishes."}</p></div>
        ))}

        {tab === "ask" && (
          <div className="split">
            <Assistant key={run.id} runId={run.id} hasAnalysis={ok && !!a?.llm_input} history={detail.explanations} onChange={load} />
            <div className="stack">
              <div className="card card--well stack-sm">
                <span className="label">How answers are checked</span>
                <p className="small muted">The model only sees the pipeline's findings, the metrics behind them and the caveats, never raw data or charts. It may reword and order the findings but not change a number. Every number in its reply is matched back: highlighted numbers were found as given, amber ones were rounded, dashed red ones were not found.</p>
              </div>
              {ok && (a?.findings?.length ?? 0) > 0 && (
                <div className="card stack-sm">
                  <span className="label">What the model starts from</span>
                  <ol style={{ margin: 0, paddingLeft: 18 }} className="small muted">{a!.findings!.map((f) => <li key={f.id}>{f.text}</li>)}</ol>
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "effort" && (
          <div className="split">
            <RunNotesForm key={`${run.id}-notes`} runId={run.id} current={run.run_notes} onSaved={load} />
            <div className="stack">
              <RpeForm runId={run.id} current={run.rpe} defaultMinutes={a?.run?.duration_min ? Math.round(a.run.duration_min) : null} onSaved={load} />
              <p className="label">RPE and notes are sent to the pipeline; saving either re-analyses the run.</p>
            </div>
          </div>
        )}

        {tab === "data" && (
          <>
            <FilesPanel detail={detail} onChange={load} />
            {ok && a?.quality?.streams && (
              <div className="stack-sm">
                <span className="label"><b>Quality</b> · per stream</span>
                <div className="table-wrap">
                  <table className="log">
                    <caption className="sr-only">Data quality per stream</caption>
                    <thead><tr><th>Stream</th><th className="r">Samples</th><th className="r">Duration</th><th className="r">Rate</th><th className="r">Kept</th><th>Complete</th></tr></thead>
                    <tbody>
                      {Object.entries(a.quality.streams).map(([name, q]) => (
                        <tr key={name}>
                          <td>{name.replace(/_/g, " ")}</td>
                          <td className="r mono">{q.samples?.toLocaleString("en-GB") ?? "–"}</td>
                          <td className="r mono">{fmtClock(q.duration_s)}</td>
                          <td className="r mono">{q.measured_hz != null ? `${q.measured_hz} Hz` : "–"}</td>
                          <td className="r mono">{q.samples_kept_pct != null ? `${q.samples_kept_pct}%` : "–"}</td>
                          <td className="mono">{q.complete == null ? "–" : q.complete ? "yes" : "no"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
            {ok && ms.length > 0 && (
              <details className="stack-sm">
                <summary className="label" style={{ cursor: "pointer" }}><b>All metrics</b> · {ms.length} computed</summary>
                <div style={{ marginTop: 12 }}><MetricsTable metrics={ms} /></div>
              </details>
            )}
          </>
        )}
      </section>
    </div>
  );
}
