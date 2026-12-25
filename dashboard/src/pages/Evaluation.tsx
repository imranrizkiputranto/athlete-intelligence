import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CartesianGrid, LabelList, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import { api, csvUrl } from "../api";
import { Icon, SectionHeader, Stat } from "../components/ui";
import { fmtDay, fmtDuration, fmtTime } from "../format";
import type { Rq3Row, Rq4ModelRow, Rq5StreamRow } from "../types";

// Evaluation across runs: RQ3 (session load vs fatigue markers), RQ4 (LLM explanations),
// RQ5 (system reliability). Every number comes from the server's evaluation tables, which
// copy values from the stored analyses and logs; the CSVs are the same rows for the report.

const EXPORTS = [
  { table: "rq3_runs", rq: "RQ3", label: "Session load and late-vs-early changes, one row per run" },
  { table: "rq4_models", rq: "RQ4", label: "Explanations grouped by model and prompt version" },
  { table: "rq4_explanations", rq: "RQ4", label: "Every explanation call, failures included" },
  { table: "rq5_streams", rq: "RQ5", label: "Every streamed phone recording: batches, loss, gaps, delay, time to result" },
  { table: "rq5_push_sessions", rq: "RQ5", label: "Every phone recording as received, batch by batch summary" },
  { table: "rq5_runs", rq: "RQ5", label: "Processing time and samples kept, one row per run" },
];

type Rq3Key = keyof Rq3Row;
const Y_OPTIONS: { key: Rq3Key; label: string; unit: string }[] = [
  { key: "contact_late_vs_early_left_pct", label: "Contact time · L", unit: "%" },
  { key: "contact_late_vs_early_right_pct", label: "Contact time · R", unit: "%" },
  { key: "asymmetry_change_pp", label: "Asymmetry", unit: "pp" },
  { key: "hr_late_vs_early_bpm", label: "Heart rate", unit: "bpm" },
  { key: "hr_drift_steady_bpm_per_min", label: "HR drift", unit: "bpm/min" },
  { key: "cadence_late_vs_early_pct", label: "Cadence", unit: "%" },
];

const cell = (v: unknown) => (v === null || v === undefined || v === "" ? "–" : String(v));
const signedCell = (v: number | null) => (v == null ? "–" : `${v > 0 ? "+" : ""}${v}`);

function Rq3({ rows }: { rows: Rq3Row[] }) {
  // Open on the first change that can be plotted (contact time needs foot pods).
  const [y, setY] = useState<Rq3Key>(() =>
    (Y_OPTIONS.find((o) => rows.some((r) => r.session_load_au != null && r[o.key] != null)) ?? Y_OPTIONS[0]).key);
  const opt = Y_OPTIONS.find((o) => o.key === y)!;
  const points = rows
    .filter((r) => r.session_load_au != null && r[y] != null)
    .map((r) => ({ x: r.session_load_au, y: r[y] as number, name: r.date ?? r.run_id }));
  const tick = { fontSize: 11, fill: "var(--ink-subtle)", fontFamily: "var(--font-mono)" };

  return (
    <div className="stack" style={{ gap: 24 }}>
      <figure className="card chart-card" style={{ margin: 0, minWidth: 0 }}>
        <div className="row between" style={{ marginBottom: 12, alignItems: "start" }}>
          <h3>Late vs early change against session load <span className="label">{opt.unit} · AU</span></h3>
          <div className="row" style={{ gap: 6 }} role="group" aria-label="Change to plot">
            {Y_OPTIONS.map((o) => (
              <button key={o.key} type="button" className="chip" aria-pressed={o.key === y} onClick={() => setY(o.key)}>{o.label}</button>
            ))}
          </div>
        </div>
        {points.length === 0 ? (
          <div className="empty"><p className="muted small">
            No run has both a session load and a {opt.label.toLowerCase()} change yet. Session load needs an RPE on the run's Effort tab;
            the changes need a steady stretch run at a matched pace.
          </p></div>
        ) : (
          <ResponsiveContainer width="100%" height={260}>
            <ScatterChart margin={{ top: 16, right: 16, bottom: 4, left: -4 }}>
              <CartesianGrid stroke="var(--line)" strokeDasharray="2 6" />
              <XAxis dataKey="x" type="number" name="Session load" unit=" AU" domain={["auto", "auto"]} tick={tick} stroke="var(--line)" />
              <YAxis dataKey="y" type="number" name={opt.label} domain={["auto", "auto"]} width={52} tick={tick} stroke="var(--line)" />
              <ZAxis range={[90, 90]} />
              <Tooltip cursor={{ stroke: "var(--line-strong)" }}
                contentStyle={{ background: "var(--surface)", border: "1px solid var(--line-strong)", borderRadius: 12, fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--ink)" }}
                formatter={(v: number, name: string) => [name === "Session load" ? `${v} AU` : `${v} ${opt.unit}`, name]} />
              <Scatter data={points} fill="var(--accent)" isAnimationActive={false}>
                <LabelList dataKey="name" position="top" style={{ fontSize: 10, fill: "var(--ink-subtle)", fontFamily: "var(--font-mono)" }} />
              </Scatter>
            </ScatterChart>
          </ResponsiveContainer>
        )}
        <figcaption className="label" style={{ marginTop: 8 }}>
          {points.length} of {rows.length} runs plotted · descriptive only: with a handful of runs there is no significance test
        </figcaption>
      </figure>

      <div className="table-wrap">
        {rows.length === 0 ? <div className="empty"><p className="muted">No analysed runs yet.</p></div> : (
          <table className="log">
            <caption className="sr-only">Session load and late-vs-early changes per run</caption>
            <thead>
              <tr>
                <th>Date</th><th>Session</th><th className="r">RPE</th><th className="r">Min</th><th className="r">Load AU</th>
                <th className="r">CT L %</th><th className="r">CT R %</th><th className="r">Asym pp</th>
                <th className="r">HR bpm</th><th className="r">Drift bpm/min</th><th className="r">Cadence %</th>
                <th>Matched by</th><th>Movement</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.run_id}>
                  <td className="mono"><Link to={`/runs/${r.run_id}`}>{cell(r.date)}</Link></td>
                  <td>{cell(r.session)}</td>
                  <td className="mono r">{cell(r.rpe)}</td>
                  <td className="mono r">{cell(r.duration_min)}</td>
                  <td className="mono r">{cell(r.session_load_au)}</td>
                  <td className="mono r">{signedCell(r.contact_late_vs_early_left_pct)}</td>
                  <td className="mono r">{signedCell(r.contact_late_vs_early_right_pct)}</td>
                  <td className="mono r">{signedCell(r.asymmetry_change_pp)}</td>
                  <td className="mono r">{signedCell(r.hr_late_vs_early_bpm)}</td>
                  <td className="mono r">{signedCell(r.hr_drift_steady_bpm_per_min)}</td>
                  <td className="mono r">{signedCell(r.cadence_late_vs_early_pct)}</td>
                  <td className="mono">{cell(r.matched_by)}</td>
                  <td>{r.movement_source}{r.analysis_source === "fixture" && <span className="badge badge--soon" style={{ marginLeft: 6 }}>example</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function Rq4({ rows }: { rows: Rq4ModelRow[] }) {
  const sum = (k: keyof Rq4ModelRow) => rows.reduce((t, r) => t + ((r[k] as number) ?? 0), 0);
  const calls = sum("calls"), failed = sum("failed"), numbers = sum("numbers");
  return (
    <div className="stack" style={{ gap: 24 }}>
      <div className="card statline" style={{ ["--cols" as string]: 4 }}>
        <Stat value={calls} label="Explanation calls" sub={failed ? `${failed} failed` : "none failed"} />
        <Stat value={numbers} label="Numbers checked" />
        <Stat value={sum("numbers_rounded")} label="Rounded" sub="quoted, but not as given" />
        <Stat value={sum("numbers_not_found")} label="Not found" sub="counted as invented" />
      </div>
      <div className="table-wrap">
        {rows.length === 0 ? (
          <div className="empty"><p className="muted">No explanations yet. Each processed run's overview, and every follow-up question, is logged here.</p></div>
        ) : (
          <table className="log">
            <caption className="sr-only">Explanations by model and prompt version</caption>
            <thead>
              <tr>
                <th>Model</th><th>Prompt</th><th className="r">Calls</th><th className="r">Failed</th>
                <th className="r">Numbers</th><th className="r">Found</th><th className="r">Rounded</th><th className="r">Not found</th>
                <th className="r">All found</th><th className="r">Median latency</th><th className="r">Cost</th><th className="r">Rating</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={`${r.model}-${r.prompt_version}`}>
                  <td className="mono">{r.model}</td>
                  <td className="mono">{r.prompt_version}</td>
                  <td className="mono r">{r.calls}</td>
                  <td className="mono r">{r.failed}</td>
                  <td className="mono r">{r.numbers}</td>
                  <td className="mono r">{r.numbers_found}</td>
                  <td className="mono r">{r.numbers_rounded}</td>
                  <td className="mono r">{r.numbers_not_found}</td>
                  <td className="mono r">{r.answers_all_found} of {r.calls - r.failed}</td>
                  <td className="mono r">{r.median_latency_ms != null ? `${(r.median_latency_ms / 1000).toFixed(1)} s` : "–"}</td>
                  <td className="mono r">${r.total_cost_usd}</td>
                  <td className="mono r">{r.mean_usefulness != null ? `${r.mean_usefulness} / 5 (${r.rated})` : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

const median = (xs: (number | null)[]) => {
  const v = xs.filter((x): x is number => x != null).sort((a, b) => a - b);
  if (!v.length) return null;
  const m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
};
const PHONE: Record<string, string> = { left: "Left foot", right: "Right foot", hr: "HR phone" };

/** RQ5 since streaming (CTI-18): one row per phone recording that became part of a run. Ignored
 *  recordings (false starts, unknown keys) and deleted test runs are left out here but stay in the CSV. */
function Rq5({ streams }: { streams: Rq5StreamRow[] }) {
  const used = streams.filter((r) => r.status === "assembled");
  const total = (k: keyof Rq5StreamRow) => used.reduce((t, r) => t + ((r[k] as number) ?? 0), 0);
  const delay = median(used.map((r) => r.median_delay_s));
  const toResult = median(used.map((r) => r.stream_end_to_processed_s));
  return (
    <div className="stack" style={{ gap: 24 }}>
      <div className="card statline" style={{ ["--cols" as string]: 4 }}>
        <Stat value={used.length} label="Phone recordings" sub={(() => { const n = new Set(used.map((r) => r.run_id)).size; return `${n} run${n === 1 ? "" : "s"}`; })()} />
        <Stat value={total("missing_messages")} label="Batches lost" sub={`of ${total("batches") + total("missing_messages")} sent`} />
        <Stat value={delay != null ? `${delay.toFixed(2)} s` : "–"} label="Batch delay" sub="median across recordings" />
        <Stat value={fmtDuration(toResult)} label="End of run to result" sub="median, includes the 2 min wait" />
      </div>
      <div className="table-wrap">
        {used.length === 0 ? <div className="empty"><p className="muted">No streamed recordings yet.</p></div> : (
          <table className="log">
            <caption className="sr-only">Streamed phone recordings: what arrived, what was lost, delay and time to result</caption>
            <thead>
              <tr>
                <th>Run</th><th>Phone</th><th className="r">Min</th><th className="r">Batches</th><th className="r">Lost</th>
                <th className="r">Samples/s</th><th className="r">Gaps</th><th className="r">Gap time</th><th className="r">Longest</th>
                <th className="r">Delay, median</th><th className="r">Delay, max</th><th className="r">To result</th>
              </tr>
            </thead>
            <tbody>
              {used.map((r) => (
                <tr key={r.stream_id}>
                  <td className="mono">{r.run_id ? <Link to={`/runs/${r.run_id}`}>{fmtDay(r.first_received_at)} {fmtTime(r.first_received_at)}</Link> : "–"}</td>
                  <td>{PHONE[r.phone] ?? r.phone}</td>
                  <td className="mono r">{r.span_s != null ? (r.span_s / 60).toFixed(1) : "–"}</td>
                  <td className="mono r">{cell(r.batches)}</td>
                  <td className="mono r">{r.missing_messages ? `${r.missing_messages} (${r.loss_pct}%)` : "0"}</td>
                  <td className="mono r">{cell(r.acc_rate_hz)}</td>
                  <td className="mono r">{cell(r.acc_gaps)}</td>
                  <td className="mono r">{r.acc_gap_total_s != null ? `${r.acc_gap_total_s} s` : "–"}</td>
                  <td className="mono r">{r.acc_longest_gap_s != null ? `${r.acc_longest_gap_s} s` : "–"}</td>
                  <td className="mono r">{r.median_delay_s != null ? `${r.median_delay_s} s` : "–"}</td>
                  <td className="mono r">{r.max_delay_s != null ? `${r.max_delay_s} s` : "–"}</td>
                  <td className="mono r">{fmtDuration(r.stream_end_to_processed_s)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <p className="label">
        Samples/s and gaps are the accelerometer's, which every motion stream shares. A batch can arrive late without being lost,
        yet samples can still go missing during a mobile-data stall, so gaps matter as much as lost batches.
      </p>
    </div>
  );
}

export default function Evaluation() {
  const [rq3, setRq3] = useState<Rq3Row[] | null>(null);
  const [rq4, setRq4] = useState<Rq4ModelRow[] | null>(null);
  const [streams, setStreams] = useState<Rq5StreamRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.rq3(), api.rq4(), api.rq5streams()])
      .then(([a, b, c]) => { setRq3(a); setRq4(b); setStreams(c); })
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <div className="wrap page stack" style={{ gap: 72 }}>
      <SectionHeader label="Evaluation · RQ3 to RQ5" title="The evidence." dim="Across every run.">
        One place for the numbers that go in the report. Each table below is also a CSV with the same rows,
        copied from the stored analyses and logs, failures included.
      </SectionHeader>

      {error && <div className="banner"><span className="badge badge--bad">Error</span> {error}</div>}

      <section className="stack-sm" aria-labelledby="exports">
        <span className="label" id="exports"><b>Exports</b> · CSV, one file per table</span>
        <div className="card exports" style={{ padding: 0, overflow: "hidden" }}>
          {EXPORTS.map((e) => (
            <a key={e.table} className="list-row" href={csvUrl(e.table)} download={`runpod_${e.table}.csv`}>
              <span className="chip">{e.rq}</span>
              <span className="stack-sm" style={{ gap: 2, flex: 1, minWidth: 0 }}>
                <span className="mono small">runpod_{e.table}.csv</span>
                <span className="small muted">{e.label}</span>
              </span>
              <Icon.arrowUpRight />
            </a>
          ))}
        </div>
      </section>

      <section className="stack" aria-labelledby="rq3">
        <SectionHeader id="rq3" n="RQ3" label="Session impact" title="Load vs change." dim="Does a harder session show more?">
          Session load is RPE times minutes. Each change compares the last steady window with the first, at matched pace where possible.
        </SectionHeader>
        {rq3 ? <Rq3 rows={rq3} /> : <p className="muted">Loading…</p>}
      </section>

      <section className="stack" aria-labelledby="rq4">
        <SectionHeader id="rq4" n="RQ4" label="Explanations" title="Every number checked." dim="By model.">
          Each call is grouped by the model that answered and the prompt version. A number not found in the pipeline's output counts as invented.
        </SectionHeader>
        {rq4 ? <Rq4 rows={rq4} /> : <p className="muted">Loading…</p>}
      </section>

      <section className="stack" aria-labelledby="rq5">
        <SectionHeader id="rq5" n="RQ5" label="System" title="Phone to result." dim="Per recording.">
          Each phone streams its run in 1 s batches over mobile data. For every recording: how much arrived, what was lost,
          how late it came, and how long from the end of the run to a stored analysis.
        </SectionHeader>
        {streams ? <Rq5 streams={streams} /> : <p className="muted">Loading…</p>}
      </section>
    </div>
  );
}
