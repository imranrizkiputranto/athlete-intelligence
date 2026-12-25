import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { STATIC } from "../config";
import { SectionHeader, Stat } from "../components/ui";
import { fmtBytes, fmtDay, fmtDuration, fmtPct, fmtSpeed, fmtTime } from "../format";
import { ROLE_LABEL } from "../components/FilesPanel";
import type { EvalSummary, RunTiming, UploadEvent } from "../types";

// RQ5: does the system collect, transfer and store data reliably and automatically?

function ResultBadge({ e }: { e: UploadEvent }) {
  const cls = e.result === "saved" ? "badge--live" : e.result === "duplicate" ? "badge--soon"
    : e.result === "incomplete" ? "badge--progress" : "badge--bad";
  return <span className={`badge ${cls}`} title={e.error ?? undefined}>{e.result} · {e.status_code}</span>;
}

export default function SystemLog() {
  const [summary, setSummary] = useState<EvalSummary | null>(null);
  const [events, setEvents] = useState<UploadEvent[] | null>(null);
  const [timings, setTimings] = useState<RunTiming[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    Promise.all([api.summary(), api.uploads(), api.runTimings()])
      .then(([s, e, t]) => { setSummary(s); setEvents(e); setTimings(t); setError(null); })
      .catch((err: Error) => setError(err.message));
  };
  useEffect(load, []);

  const u = summary?.uploads;

  return (
    <section className="wrap page">
      <SectionHeader label="System log · RQ5" title="Every transfer." dim="Failures included.">
        Logged by the server from the first byte. Rejected uploads stay in the log: they are the evidence for reliability.
      </SectionHeader>

      {error && <div className="banner" style={{ marginBottom: 24 }}><span className="badge badge--bad">Error</span> {error}</div>}

      <div className="card statline" style={{ marginBottom: 48, ["--cols" as string]: 5 }}>
        <Stat value={fmtPct(u?.success_rate)} label="Uploads accepted" sub={u ? `${u.accepted} of ${u.attempts}` : undefined} />
        <Stat value={u?.rejected ?? "–"} label="Rejected" sub={u?.incomplete ? `bad key, CRC or path · ${u.incomplete} cut short` : "bad key, CRC or path"} />
        <Stat value={fmtSpeed(u?.median_kbps)} label="Median speed" />
        <Stat value={fmtDuration(summary?.runs.median_upload_to_processed_s)} label="Upload to result" />
        <Stat value={u ? fmtBytes(u.bytes_stored) : "–"} label="Stored" />
      </div>

      <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
        <h2 className="display" style={{ fontSize: 36 }}>Uploads</h2>
        {!STATIC && <button type="button" className="btn btn--sm" onClick={load}>Refresh</button>}
      </div>
      <div className="table-wrap" style={{ marginBottom: 48 }}>
        {events && events.length === 0 ? (
          <div className="empty"><p className="muted">No uploads logged yet.</p></div>
        ) : (
          <table className="log">
            <caption className="sr-only">Upload events, newest first</caption>
            <thead>
              <tr>
                <th>Time</th><th>Source</th><th>File</th>
                <th className="r">Size</th><th className="r">Duration</th><th className="r">Speed</th>
                <th>Result</th><th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {(events ?? []).map((e) => (
                <tr key={e.id}>
                  <td className="mono">{fmtDay(e.received_at)} {fmtTime(e.received_at)}</td>
                  <td className="mono">{e.kind === "pod" ? e.pod_id : e.kind === "phone" && e.role ? ROLE_LABEL[e.role] : "heart rate"}</td>
                  <td className="mono">{e.run_id ? <Link to={`/runs/${e.run_id}`}>{e.file_name}</Link> : e.file_name}</td>
                  <td className="mono r">{e.bytes_received ? fmtBytes(e.bytes_received) : "–"}</td>
                  <td className="mono r">{e.duration_ms != null ? `${e.duration_ms} ms` : "–"}</td>
                  <td className="mono r">{fmtSpeed(e.throughput_kbps)}</td>
                  <td><ResultBadge e={e} /></td>
                  <td className="muted small" style={{ whiteSpace: "normal", minWidth: 200 }}>{e.error ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <h2 className="display" style={{ fontSize: 36, marginBottom: 12 }}>Processing</h2>
      <div className="table-wrap">
        {timings && timings.length === 0 ? (
          <div className="empty"><p className="muted">No runs processed yet.</p></div>
        ) : (
          <table className="log">
            <caption className="sr-only">Processing time per run</caption>
            <thead>
              <tr>
                <th>Run</th><th>Pods</th><th>Analysis</th>
                <th className="r">Processing</th><th className="r">Upload to result</th><th>Error</th>
              </tr>
            </thead>
            <tbody>
              {(timings ?? []).map((t) => (
                <tr key={t.id}>
                  <td><Link to={`/runs/${t.id}`}>{fmtDay(t.created_at)} {fmtTime(t.created_at)}</Link></td>
                  <td className="mono">{t.pods.join(" + ") || "–"}</td>
                  <td className="mono">{t.analysis_source ?? t.status}</td>
                  <td className="mono r">{fmtDuration(t.processing_s)}</td>
                  <td className="mono r">{fmtDuration(t.upload_to_processed_s)}</td>
                  <td className="muted small">{t.error ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
