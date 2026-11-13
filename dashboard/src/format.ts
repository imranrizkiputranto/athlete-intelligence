export const fmtDate = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
    : "unknown";

export const fmtNum = (v: number | null | undefined, unit = "") =>
  v === null || v === undefined ? "–" : `${v}${unit ? ` ${unit}` : ""}`;

export const fmtBytes = (b: number) => (b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${(b / 1e3).toFixed(0)} KB`);

export const fmtDuration = (s: number | undefined) => {
  if (s === undefined) return "–";
  const m = Math.floor(s / 60);
  return `${m} min ${Math.round(s % 60)} s`;
};
