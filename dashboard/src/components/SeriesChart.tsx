import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Analysis, Series } from "../types";

// Series colours read the theme tokens, so charts follow light and dark mode.
const COLOURS = ["var(--accent)", "var(--ink)", "var(--ink-subtle)"];
const DASH = [undefined, "6 4", "2 4"];

export default function SeriesChart({ series, segments }: { series: Series; segments?: Analysis["segments"] }) {
  const keys = Object.keys(series.values);
  const rows = series.t_s.map((t, i) => {
    const row: Record<string, number> = { min: +(t / 60).toFixed(2) };
    for (const k of keys) row[k] = series.values[k][i];
    return row;
  });

  return (
    <figure className="card chart-card" style={{ margin: 0 }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
        <h3>{series.label} <span className="mono subtle">{series.unit}</span></h3>
        <div className="legend mono subtle">
          {keys.length > 1 && keys.map((k, i) => (
            <span key={k}><i style={{ background: COLOURS[i % COLOURS.length] }} />{k}</span>
          ))}
          {segments?.early && <span><i style={{ background: "var(--surface-2)", border: "1px solid var(--rule)" }} />early / late</span>}
        </div>
      </div>
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: -8 }}>
          <CartesianGrid stroke="var(--rule)" strokeDasharray="2 6" vertical={false} />
          <XAxis dataKey="min" type="number" domain={["dataMin", "dataMax"]} unit=" min"
            tick={{ fontSize: 11, fill: "var(--ink-subtle)", fontFamily: "var(--font-mono)" }} stroke="var(--rule)" />
          <YAxis domain={["auto", "auto"]} width={48}
            tick={{ fontSize: 11, fill: "var(--ink-subtle)", fontFamily: "var(--font-mono)" }} stroke="var(--rule)" />
          <Tooltip
            contentStyle={{ background: "var(--surface)", border: "2px solid var(--line)", borderRadius: 8, boxShadow: "3px 3px 0 var(--shadow)", fontFamily: "var(--font-mono)", fontSize: 12 }}
            labelStyle={{ color: "var(--ink-subtle)" }}
            formatter={(v: number, name: string) => [`${v} ${series.unit}`, name]}
            labelFormatter={(m: number) => `${m} min`} />
          {segments?.early && <ReferenceArea x1={segments.early.start_s / 60} x2={segments.early.end_s / 60} fill="var(--ink)" fillOpacity={0.05} />}
          {segments?.late && <ReferenceArea x1={segments.late.start_s / 60} x2={segments.late.end_s / 60} fill="var(--accent)" fillOpacity={0.1} />}
          {keys.map((k, i) => (
            <Line key={k} dataKey={k} stroke={COLOURS[i % COLOURS.length]} strokeDasharray={DASH[i % DASH.length]}
              dot={false} strokeWidth={2.5} isAnimationActive={false} />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </figure>
  );
}
