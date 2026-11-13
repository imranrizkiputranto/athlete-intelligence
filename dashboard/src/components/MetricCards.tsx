import { fmtNum } from "../format";
import type { Metric } from "../types";

export default function MetricCards({ metrics }: { metrics: Metric[] }) {
  return (
    <div className="metrics">
      {metrics.map((m) => (
        <div className="card metric" key={m.id}>
          <div className="metric-label">{m.label}</div>
          <div className="metric-value">
            {fmtNum(m.value)} <span className="unit">{m.unit}</span>
          </div>
          {(m.early !== null || m.late !== null) && (
            <div className="muted small">
              early {fmtNum(m.early)} → late {fmtNum(m.late)}
              {m.change_pct !== null && (
                <span className={m.change_pct > 0 ? "up" : "down"}>
                  {" "}({m.change_pct > 0 ? "+" : ""}{m.change_pct}%)
                </span>
              )}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
