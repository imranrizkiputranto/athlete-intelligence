// Contract-shaped metric views: findings, early vs late comparisons, and the full metrics table.
import { caveatText, earlyLate, quantityLabel, signed } from "../contract";
import type { Finding, Metric } from "../types";

const CONF: Record<Finding["confidence"], string> = { high: "badge--live", moderate: "badge--progress", low: "badge--soon" };
const STATUS: Record<Metric["status"], string> = { ok: "badge--live", caveat: "badge--progress", not_valid: "badge--bad", not_computed: "badge--soon" };

export function StatusBadge({ m }: { m: Metric }) {
  return <span className={`badge ${STATUS[m.status]}`} title={m.caveats.map(caveatText).join(" ")}>{m.status.replace("_", " ")}</span>;
}

export function Findings({ findings }: { findings: Finding[] }) {
  if (!findings.length) return <div className="card"><p className="muted">The pipeline found nothing it could state with the data in this run.</p></div>;
  return (
    <ol className="rows" style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {findings.map((f, i) => (
        <li key={f.id} className="list-row" style={{ gridTemplateColumns: "56px minmax(0, 1fr) auto" }}>
          <span className="rq-id">{String(i + 1).padStart(2, "0")}</span>
          <div className="stack-sm" style={{ gap: 6 }}>
            <p>{f.text}</p>
            <span className="label">{f.kind.replace(/_/g, " ")}</span>
          </div>
          <span className={`badge ${CONF[f.confidence]}`} title="Confidence set by the pipeline from the metric status and its 95% interval">{f.confidence}</span>
        </li>
      ))}
    </ol>
  );
}

/** Early and late bars on a shared, zoomed scale so small changes stay visible. */
function Bars({ early, late, unit }: { early: number; late: number; unit: string }) {
  const hi = Math.max(early, late), lo = Math.min(early, late);
  const floor = lo > 0 ? lo * 0.85 : 0;
  const pct = (v: number) => `${Math.max(4, ((v - floor) / ((hi - floor) || 1)) * 100)}%`;
  return (
    <div className="stack-sm" style={{ gap: 8 }}>
      <div className="compare"><span>Early</span><div className="bar"><i style={{ width: pct(early) }} /></div><span>{early} {unit}</span></div>
      <div className="compare"><span>Late</span><div className="bar bar--late"><i style={{ width: pct(late) }} /></div><span>{late} {unit}</span></div>
    </div>
  );
}

export function EarlyLate({ metrics }: { metrics: Metric[] }) {
  const rows = earlyLate(metrics);
  if (!rows.length) return <div className="card"><p className="muted">No early vs late comparison in this run (for example, no steady segment).</p></div>;
  return (
    <div className="metrics">
      {rows.map((c) => {
        const head = c.change ?? c.late ?? c.early!;
        const side = c.side === "left" ? " · left" : c.side === "right" ? " · right" : "";
        const caveats = [...new Set([...(c.change?.caveats ?? []), ...(c.early?.caveats ?? []), ...(c.late?.caveats ?? [])])];
        return (
          <div className="card metric" key={c.key}>
            <div className="row between" style={{ gap: 8 }}>
              <span className="label">{quantityLabel(c.quantity)}{side}</span>
              <StatusBadge m={head} />
            </div>
            {c.change ? (
              <span className="big">
                <span className={c.change.value != null && c.change.value > 0 ? "up" : ""}>{signed(c.change)}</span>
                <span className="unit">{c.change.unit} late vs early</span>
              </span>
            ) : <span className="big">–</span>}
            {c.change?.ci95 && <span className="label">95% interval {c.change.ci95[0]} to {c.change.ci95[1]} {c.change.unit}</span>}
            {c.early?.value != null && c.late?.value != null && <Bars early={c.early.value} late={c.late.value} unit={c.early.unit} />}
            {caveats.length > 0 && <p className="small muted">{caveats.map(caveatText).join(" ")}</p>}
          </div>
        );
      })}
    </div>
  );
}

export function MetricsTable({ metrics }: { metrics: Metric[] }) {
  return (
    <div className="table-wrap">
      <table className="log">
        <caption className="sr-only">Every metric the pipeline computed for this run</caption>
        <thead><tr><th>Metric</th><th className="r">Value</th><th className="r">n</th><th>95% interval</th><th>Status</th><th>Method</th></tr></thead>
        <tbody>
          {metrics.map((m) => (
            <tr key={m.id}>
              <td style={{ whiteSpace: "normal", minWidth: 240 }}>{m.label}<div className="label">{m.id}</div></td>
              <td className="r mono">{m.value ?? "–"} {m.value != null ? m.unit : ""}</td>
              <td className="r mono">{m.n ?? "–"}</td>
              <td className="mono">{m.ci95 ? `${m.ci95[0]} to ${m.ci95[1]}` : "–"}</td>
              <td><StatusBadge m={m} /></td>
              <td className="small muted" style={{ whiteSpace: "normal", minWidth: 220 }}>{m.method}{m.caveats.length ? ` · ${m.caveats.map(caveatText).join(" ")}` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
