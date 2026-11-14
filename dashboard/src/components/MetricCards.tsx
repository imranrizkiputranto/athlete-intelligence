import { fmtNum } from "../format";
import type { Metric } from "../types";

/** Early vs late as two bars on a shared, zoomed scale so small changes stay visible. */
function Compare({ early, late }: { early: number; late: number }) {
  const hi = Math.max(early, late), lo = Math.min(early, late);
  const floor = lo > 0 ? lo * 0.85 : 0;
  const pct = (v: number) => `${Math.max(4, ((v - floor) / ((hi - floor) || 1)) * 100)}%`;
  return (
    <div className="stack-sm" style={{ gap: 8 }}>
      <div className="compare"><span>Early</span><div className="bar"><i style={{ width: pct(early) }} /></div><span>{early}</span></div>
      <div className="compare"><span>Late</span><div className="bar bar--late"><i style={{ width: pct(late) }} /></div><span>{late}</span></div>
    </div>
  );
}

export default function MetricCards({ metrics }: { metrics: Metric[] }) {
  return (
    <div className="metrics">
      {metrics.map((m) => (
        <div className="card metric" key={m.id}>
          <span className="label">{m.label}</span>
          <span className="big">{fmtNum(m.value)}<span className="unit">{m.unit}</span></span>
          {m.change_pct != null && (
            <span className="mono">
              <span className={m.change_pct > 0 ? "up" : "subtle"}>{m.change_pct > 0 ? "▲ +" : "▼ "}{m.change_pct}%</span>
              <span className="subtle"> late vs early</span>
            </span>
          )}
          {m.early != null && m.late != null && <Compare early={m.early} late={m.late} />}
        </div>
      ))}
    </div>
  );
}
