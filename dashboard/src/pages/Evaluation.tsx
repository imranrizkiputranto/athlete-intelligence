import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CartesianGrid, LabelList, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import { api, csvUrl } from "../api";
import { Icon, SectionHeader, Stat, StatusBadge } from "../components/ui";
import { fmtDay, fmtDuration, fmtTime } from "../format";
import type { Rq3Row, Rq4ModelRow, Rq5RunRow } from "../types";

// Evaluation across runs: RQ3 (session load vs fatigue markers), RQ4 (LLM explanations),
// RQ5 (system reliability). Every number comes from the server's evaluation tables, which
// copy values from the stored analyses and logs; the CSVs are the same rows for the report.

const EXPORTS = [
  { table: "rq3_runs", rq: "RQ3", label: "Session load and late-vs-early changes, one row per run" },
  { table: "rq4_models", rq: "RQ4", label: "Explanations grouped by model and prompt version" },
  { table: "rq4_explanations", rq: "RQ4", label: "Every explanation call, failures included" },
  { table: "rq5_uploads", rq: "RQ5", label: "Every upload attempt, rejected ones included" },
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
            contact time and asymmetry need foot-pod data.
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
          <div className="empty"><p className="muted">No explanations yet. Ask about a run on its Ask tab and the call is logged here.</p></div>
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

function Rq5({ rows }: { rows: Rq5RunRow[] }) {
  return (
    <div className="table-wrap">
      {rows.length === 0 ? <div className="empty"><p className="muted">No runs yet.</p></div> : (
        <table className="log">
          <caption className="sr-only">Processing time and samples kept per run</caption>
          <thead>
            <tr>
              <th>Run</th><th>Status</th><th>Pods</th><th>Analysis</th>
              <th className="r">Processing</th><th className="r">Upload to result</th><th className="r">Streams</th><th className="r">Kept, lowest</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.run_id}>
                <td className="mono"><Link to={`/runs/${r.run_id}`}>{fmtDay(r.created_at)} {fmtTime(r.created_at)}</Link></td>
                <td><StatusBadge status={r.status} /></td>
                <td className="mono">{r.pods || "–"}</td>
                <td className="mono">{r.analysis_source ?? "–"}</td>
                <td className="mono r">{fmtDuration(r.processing_s)}</td>
                <td className="mono r">{fmtDuration(r.upload_to_processed_s)}</td>
                <td className="mono r">{r.streams || "–"}</td>
                <td className="mono r">{r.samples_kept_min_pct != null ? `${r.samples_kept_min_pct}%` : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export default function Evaluation() {
  const [rq3, setRq3] = useState<Rq3Row[] | null>(null);
  const [rq4, setRq4] = useState<Rq4ModelRow[] | null>(null);
  const [rq5, setRq5] = useState<Rq5RunRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.rq3(), api.rq4(), api.rq5()])
      .then(([a, b, c]) => { setRq3(a); setRq4(b); setRq5(c); })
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
            <a key={e.table} className="list-row" href={csvUrl(e.table)} download>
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
        <SectionHeader id="rq5" n="RQ5" label="System" title="Upload to result." dim="Per run.">
          How long each run took from its last upload to a stored analysis, and the lowest share of samples kept across its streams.
          Every single transfer is in the <Link to="/system">System log</Link>.
        </SectionHeader>
        {rq5 ? <Rq5 rows={rq5} /> : <p className="muted">Loading…</p>}
      </section>
    </div>
  );
}
