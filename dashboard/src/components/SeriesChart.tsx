import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Figure, Segment } from "../types";

// Series colours read the theme tokens, so charts follow light and dark mode.
const COLOURS = ["var(--accent)", "var(--chart-2)", "var(--ink-subtle)"];
const DASH = [undefined, "6 4", "2 4"];

interface Props {
  label: string;
  unit: string;
  series: { name: string; fig: Figure }[];
  segments?: Segment[];
  windows?: { early?: [number, number]; late?: [number, number] };
}

/** One chart of contract figures ({t_s, values, unit}); several series are merged on time. */
export default function SeriesChart({ label, unit, series, segments, windows }: Props) {
  const byT = new Map<number, Record<string, number | null>>();
  series.forEach(({ name, fig }) => {
    fig.t_s.forEach((t, i) => {
      const k = Math.round(t * 10) / 10;
      const row = byT.get(k) ?? { min: +(t / 60).toFixed(3) };
      row[name] = fig.values[i];
      byT.set(k, row);
    });
  });
  const rows = [...byT.entries()].sort((a, b) => a[0] - b[0]).map(([, r]) => r);
  const stops = (segments ?? []).filter((s) => s.kind === "stop" || s.kind === "recovery");

  return (
    <figure className="card chart-card" style={{ margin: 0, minWidth: 0 }}>
      <div className="row between" style={{ marginBottom: 12 }}>
        <h3>{label} <span className="label">{unit}</span></h3>
        <div className="legend label">
          {series.length > 1 && series.map((s, i) => <span key={s.name}><i style={{ background: COLOURS[i % COLOURS.length] }} />{s.name}</span>)}
          {windows?.early && <span><i style={{ background: "var(--accent-soft)" }} />early / late window</span>}
        </div>
      </div>
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={rows} margin={{ top: 8, right: 24, bottom: 0, left: -8 }}>
          <CartesianGrid stroke="var(--line)" strokeDasharray="2 6" vertical={false} />
          <XAxis dataKey="min" type="number" domain={["dataMin", "dataMax"]} unit=" min" tickFormatter={(v: number) => String(Math.round(v))}
            tick={{ fontSize: 11, fill: "var(--ink-subtle)", fontFamily: "var(--font-mono)" }} stroke="var(--line)" />
          <YAxis domain={["auto", "auto"]} width={48}
            tick={{ fontSize: 11, fill: "var(--ink-subtle)", fontFamily: "var(--font-mono)" }} stroke="var(--line)" />
          <Tooltip
            contentStyle={{ background: "var(--surface)", border: "1px solid var(--line-strong)", borderRadius: 12, fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--ink)" }}
            labelStyle={{ color: "var(--ink-subtle)" }}
            formatter={(v: number, name: string) => [`${v} ${unit}`, name]}
            labelFormatter={(m: number) => `${m.toFixed(1)} min`} />
          {stops.map((s) => <ReferenceArea key={s.id} x1={s.t_start_s / 60} x2={s.t_end_s / 60} fill="var(--ink)" fillOpacity={0.06} />)}
          {windows?.early && <ReferenceArea x1={windows.early[0] / 60} x2={windows.early[1] / 60} fill="var(--ink)" fillOpacity={0.05} label={{ value: "early", position: "insideTop", fontSize: 10, fill: "var(--ink-subtle)" }} />}
          {windows?.late && <ReferenceArea x1={windows.late[0] / 60} x2={windows.late[1] / 60} fill="var(--accent)" fillOpacity={0.1} label={{ value: "late", position: "insideTop", fontSize: 10, fill: "var(--ink-subtle)" }} />}
          {series.map((s, i) => (
            <Line key={s.name} dataKey={s.name} stroke={COLOURS[i % COLOURS.length]} strokeDasharray={DASH[i % DASH.length]}
              dot={false} strokeWidth={2.25} isAnimationActive={false} connectNulls />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </figure>
  );
}
