import { CartesianGrid, Legend, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Series } from "../types";

const COLOURS = ["#1d6fb8", "#c4622d", "#2e8b57", "#7a4fb5"];

interface Segments {
  early?: { start_s: number; end_s: number };
  late?: { start_s: number; end_s: number };
}

export default function SeriesChart({ series, segments }: { series: Series; segments?: Segments }) {
  const keys = Object.keys(series.values);
  // Recharts wants one object per x value: { min: 0.5, left: 241, right: 243 }
  const rows = series.t_s.map((t, i) => {
    const row: Record<string, number> = { min: +(t / 60).toFixed(2) };
    for (const k of keys) row[k] = series.values[k][i];
    return row;
  });

  return (
    <div className="card">
      <h2>
        {series.label} <span className="muted small">({series.unit})</span>
      </h2>
      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
          <XAxis dataKey="min" type="number" domain={["dataMin", "dataMax"]} unit=" min" tick={{ fontSize: 12 }} />
          <YAxis domain={["auto", "auto"]} tick={{ fontSize: 12 }} width={44} />
          <Tooltip formatter={(v: number) => `${v} ${series.unit}`} labelFormatter={(m: number) => `${m} min`} />
          {segments?.early && (
            <ReferenceArea x1={segments.early.start_s / 60} x2={segments.early.end_s / 60} fill="#1d6fb8" fillOpacity={0.06} label={{ value: "early", position: "insideTop", fontSize: 11 }} />
          )}
          {segments?.late && (
            <ReferenceArea x1={segments.late.start_s / 60} x2={segments.late.end_s / 60} fill="#c4622d" fillOpacity={0.06} label={{ value: "late", position: "insideTop", fontSize: 11 }} />
          )}
          {keys.length > 1 && <Legend />}
          {keys.map((k, i) => (
            <Line key={k} dataKey={k} stroke={COLOURS[i % COLOURS.length]} dot={false} strokeWidth={2} isAnimationActive={false} />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
