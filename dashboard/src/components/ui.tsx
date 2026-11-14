// Shared pieces: icons, section headers, badges, stats, sparkline, reveal-on-scroll.
import { useEffect, type ReactNode } from "react";
import type { RunStatus } from "../types";

const stroke = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round" } as const;

export const Icon = {
  spark: () => (<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2c.6 5.2 4.8 9.4 10 10-5.2.6-9.4 4.8-10 10-.6-5.2-4.8-9.4-10-10 5.2-.6 9.4-4.8 10-10z" /></svg>),
  bolt: () => (<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M13 2L4.5 13.5H11L10 22l8.5-11.5H12L13 2z" /></svg>),
  arrowUp: () => (<svg viewBox="0 0 24 24" {...stroke} strokeWidth={2.4} aria-hidden="true"><path d="M12 19V5" /><path d="M5 12l7-7 7 7" /></svg>),
  arrowRight: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M5 12h14" /><path d="M13 6l6 6-6 6" /></svg>),
  arrowUpRight: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M7 17L17 7" /><path d="M8 7h9v9" /></svg>),
  chevron: () => (<svg viewBox="0 0 24 24" {...stroke} strokeWidth={2.4} aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>),
  moon: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" /></svg>),
  sun: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>),
  home: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M3 11l9-7 9 7" /><path d="M5 10v10h14V10" /></svg>),
  activity: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M3 12h4l3-8 4 16 3-8h4" /></svg>),
  chart: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M4 20V4" /><path d="M4 20h16" /><circle cx="9" cy="14" r="1.5" /><circle cx="13" cy="10" r="1.5" /><circle cx="18" cy="7" r="1.5" /></svg>),
  server: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><rect x="3" y="4" width="18" height="7" rx="2" /><rect x="3" y="13" width="18" height="7" rx="2" /><path d="M7 7.5h.01M7 16.5h.01" /></svg>),
  upload: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M12 16V4" /><path d="M7 9l5-5 5 5" /><path d="M4 20h16" /></svg>),
  refresh: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7" /><path d="M20 5v6h-6" /></svg>),
};

export function Spark() {
  return <span className="spark-mark" aria-hidden="true"><Icon.spark /></span>;
}

/** "01 / How it works" label, then a two-tone condensed headline. */
export function SectionHeader({ n, label, title, dim, children, id }: {
  n?: string; label: string; title: string; dim?: string; children?: ReactNode; id?: string;
}) {
  return (
    <header className="section-head">
      <span className="label">{n && <b>{n} / </b>}{label}</span>
      <h2 id={id} className="display h-section">{title}{dim && <span className="dim">{dim}</span>}</h2>
      {children && <p className="lead">{children}</p>}
    </header>
  );
}

const STATUS: Record<RunStatus, { label: string; cls: string }> = {
  processed: { label: "Processed", cls: "badge--live" },
  processing: { label: "Processing", cls: "badge--progress" },
  received: { label: "Queued", cls: "badge--progress" },
  failed: { label: "Failed", cls: "badge--bad" },
  empty: { label: "Empty", cls: "badge--soon" },
};

export function StatusBadge({ status }: { status: RunStatus }) {
  const s = STATUS[status] ?? { label: status, cls: "" };
  return <span className={`badge ${s.cls}`}>{s.label}</span>;
}

export function Stat({ value, unit, label, sub }: { value: ReactNode; unit?: string; label: string; sub?: ReactNode }) {
  return (
    <div className="stat">
      <span className="label">{label}</span>
      <span className="big">{value}{unit && <span className="unit">{unit}</span>}</span>
      {sub && <span className="delta">{sub}</span>}
    </div>
  );
}

/** Small area line chart from a list of values (no axes). */
export function Sparkline({ values, label }: { values: number[]; label?: string }) {
  if (values.length < 2) return null;
  const w = 300, h = 60, pad = 4;
  const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const pts = values.map((v, i) => [(i / (values.length - 1)) * w, pad + (1 - (v - min) / span) * (h - pad * 2)]);
  const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img" aria-label={label ?? "Trend"}>
      <path className="area" d={`${line} L${w},${h} L0,${h} Z`} />
      <path className="line" d={line} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** Fade sections up once as they enter the viewport; content stays visible if the observer never runs. */
export function useReveal(deps: unknown[] = []) {
  useEffect(() => {
    if (!("IntersectionObserver" in window)) {
      document.documentElement.classList.add("no-io");
      return;
    }
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }, { rootMargin: "0px 0px -8% 0px" });
    document.querySelectorAll(".reveal:not(.in)").forEach((el) => io.observe(el));
    return () => io.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}
