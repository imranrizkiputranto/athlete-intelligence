import { fmtNum } from "../format";
import type { Metric } from "../types";

/** Early vs late as two bars on a shared scale, so the change is visible at a glance. */
function Compare({ early, late }: { early: number; late: number }) {
  const max = Math.max(Math.abs(early), Math.abs(late)) || 1;
  const min = Math.min(early, late);
  // Zoom into the range the values sit in so small changes stay visible.
  const floor = min > 0 ? min * 0.85 : 0;
  const pct = (v: number) => `${Math.max(4, ((v - floor) / (max - floor)) * 100)}%`;
  return (
    <div className="stack-sm" style={{ gap: 6 }}>
      <div className="compare"><span className="subtle">EARLY</span><span>{early}</span><div className="compare-bar"><i style={{ width: pct(early), opacity: 0.55 }} /></div></div>
      <div className="compare"><span className="subtle">LATE</span><span>{late}</span><div className="compare-bar"><i style={{ width: pct(late) }} /></div></div>
    </div>
  );
}

export default function MetricCards({ metrics }: { metrics: Metric[] }) {
  return (
    <div className="grid-3" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 16 }}>
      {metrics.map((m, i) => (
        <div className={`card metric-card${i === 0 ? "" : ""}`} key={m.id}>
          <span className="mono subtle">{m.label}</span>
          <span className="stat-value">{fmtNum(m.value)}<span className="unit">{m.unit}</span></span>
          {m.change_pct != null && (
            <span className="mono small">
              <span className={m.change_pct > 0 ? "delta-up" : ""}>{m.change_pct > 0 ? "+" : ""}{m.change_pct}%</span>
              <span className="subtle"> late vs early</span>
            </span>
          )}
          {m.early != null && m.late != null && <Compare early={m.early} late={m.late} />}
        </div>
      ))}
    </div>
  );
}
