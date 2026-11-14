export const fmtDate = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
    : "Unknown";

export const fmtDay = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "Unknown";

export const fmtTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";

export const fmtNum = (v: number | null | undefined, unit = "") =>
  v === null || v === undefined ? "–" : `${v}${unit ? ` ${unit}` : ""}`;

export const fmtBytes = (b: number) =>
  b >= 1e9 ? `${(b / 1e9).toFixed(2)} GB` : b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${(b / 1e3).toFixed(0)} KB`;

export const fmtDuration = (s: number | undefined | null) => {
  if (s === undefined || s === null) return "–";
  if (s < 1) return `${Math.round(s * 1000)} ms`;
  const m = Math.floor(s / 60);
  return m ? `${m} min ${Math.round(s % 60)} s` : `${s.toFixed(1)} s`;
};

export const fmtPct = (r: number | null | undefined) => (r === null || r === undefined ? "–" : `${Math.round(r * 1000) / 10}%`);

export const fmtSpeed = (kbps: number | null | undefined) =>
  kbps === null || kbps === undefined ? "–" : kbps >= 1024 ? `${(kbps / 1024).toFixed(1)} MB/s` : `${Math.round(kbps)} KB/s`;

/** Short metric names for small tiles. */
export const shortLabel = (label: string) =>
  label
    .replace("Left-right contact time asymmetry", "Asymmetry")
    .replace("Ground contact time", "Contact time")
    .replace(/Heart-rate drift.*/, "HR drift");

/** Race-clock style duration for stat tiles: 30:00 or 1:02:05. */
export const fmtClock = (s: number | null | undefined) => {
  if (s === null || s === undefined) return "–";
  const t = Math.round(s), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60;
  const mm = h ? String(m).padStart(2, "0") : String(m);
  return `${h ? `${h}:` : ""}${mm}:${String(sec).padStart(2, "0")}`;
};
