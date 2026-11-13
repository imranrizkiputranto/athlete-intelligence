// Small shared pieces of the design system: icons, badges, section headers, stat tiles.
import { useEffect, type ReactNode } from "react";
import type { RunStatus } from "../types";

const stroke = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round" } as const;

export const Icon = {
  spark: () => (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M12 2c.6 5.2 4.8 9.4 10 10-5.2.6-9.4 4.8-10 10-.6-5.2-4.8-9.4-10-10 5.2-.6 9.4-4.8 10-10z" />
    </svg>
  ),
  arrowUp: () => (<svg viewBox="0 0 24 24" {...stroke} strokeWidth={2.4} aria-hidden="true"><path d="M12 19V5" /><path d="M5 12l7-7 7 7" /></svg>),
  arrowRight: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M5 12h14" /><path d="M13 6l6 6-6 6" /></svg>),
  chevron: () => (<svg viewBox="0 0 24 24" {...stroke} strokeWidth={2.4} aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>),
  moon: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" /></svg>),
  sun: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>),
  menu: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>),
  close: () => (<svg viewBox="0 0 24 24" {...stroke} strokeWidth={2.2} aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>),
  pulse: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M3 12h4l3-8 4 16 3-8h4" /></svg>),
  layers: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M12 3l9 5-9 5-9-5 9-5z" /><path d="M3 13l9 5 9-5" /></svg>),
  shield: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3z" /><path d="M9 12l2 2 4-4" /></svg>),
  upload: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M12 16V4" /><path d="M7 9l5-5 5 5" /><path d="M4 20h16" /></svg>),
  refresh: () => (<svg viewBox="0 0 24 24" {...stroke} aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7" /><path d="M20 5v6h-6" /></svg>),
};

export function Spark() {
  return <span className="spark" aria-hidden="true"><Icon.spark /></span>;
}

export function SectionHeader({ eyebrow, title, children, id }: { eyebrow: string; title: string; children?: ReactNode; id?: string }) {
  return (
    <header className="section-head">
      <span className="eyebrow mono">{eyebrow}</span>
      <h2 id={id}>{title}</h2>
      {children && <p className="muted">{children}</p>}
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

export function Stat({ value, unit, label, accent, sub }: { value: ReactNode; unit?: string; label: string; accent?: boolean; sub?: ReactNode }) {
  return (
    <div className={`stat${accent ? " stat--accent" : ""}`}>
      <span className="stat-value">{value}{unit && <span className="unit">{unit}</span>}</span>
      <span className="mono subtle">{label}</span>
      {sub && <span className="stat-delta">{sub}</span>}
    </div>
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
