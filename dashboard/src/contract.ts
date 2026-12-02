// Helpers for the analysis-output contract (docs/contracts/analysis-output.md v0.1).
import type { Analysis, Figure, Metric } from "./types";

export const KNOWN_CONTRACTS = ["analysis-output v0.1"];

/** Plain-English wording for the caveat codes in contract section 6. */
export const CAVEAT_TEXT: Record<string, string> = {
  phone_not_foot: "Movement came from a phone, so foot-only metrics (contact time, asymmetry, foot strike) are not valid.",
  single_pod: "Only one foot was recorded, so there is no left-right asymmetry.",
  no_speed_matched_by_cadence: "Early and late windows were matched by cadence, not by speed.",
  no_pace_match: "Early and late windows were compared without matching pace.",
  marker_missing_start: "The start jump marker was not found, so syncing is less reliable.",
  marker_missing_end: "The end jump marker was not found, so clock drift is not corrected.",
  hr_shared_clock: "Heart rate is timed through the phone's clock; Bluetooth delay is unknown.",
  gaps_present: "There are gaps in the data inside a comparison window.",
  skewed_distribution: "Values were skewed, so medians are used.",
  short_window: "A comparison window is shorter than configured.",
  drift_measure_ours: "HR drift: the idea (heart rate rising at a constant speed) is sourced, but the bpm per minute slope is this project's own measure, and drift often starts only after 15 to 20 min.",
  msdi_method: "Foot angles use the simpler MSDI method (Falbriard 2020): about 4° high at landing and less reliable for forefoot strikers.",
  definition_unsourced: "The definition of this metric is not yet backed by a source read in full.",
  autocorrelated_series: "The series are autocorrelated, so the effective sample is small.",
  exploratory_small_n: "Few minutes or runs: descriptive only.",
  no_independent_reference: "Accuracy has not been checked against an independent reference yet (RQ1).",
  no_hr: "No heart-rate stream in this run.",
  stream_empty: "A stream had fewer than 2 samples.",
  rate_off_nominal: "A stream's sampling rate differs from its nominal rate.",
  clipping_suspected: "Some samples hit full scale or stuck at an extreme.",
  flatline_present: "All channels stayed unchanged for a while (flatline).",
  hr_out_of_range: "Some heart-rate samples were outside the plausible range.",
  units_check_failed: "A reader's units check failed.",
  drift_not_corrected: "One clock has no end marker, so its drift is not corrected.",
  aligned_by_utc: "A clock had no marker and was aligned by wall-clock time.",
  stream_unaligned: "A clock could not be aligned at all.",
  speed_from_run_notes: "Pace was matched using the treadmill speeds entered in the run notes (entered, not measured).",
  no_run_notes: "No speed schedule entered, so segments are running blocks between stops.",
  no_steady_segment: "No steady segment, so there is no early vs late comparison.",
  ct_low_rate: "Contact time comes from a foot phone at about 100 Hz; the method was validated at 500 Hz on a sensor fixed to the shoe, so compare changes within this run only.",
  sensor_moved: "A foot phone shifted on the foot by more than 10° during the run; the analysis follows it minute by minute, but contact-time changes of a few percent may partly reflect it.",
  marker_transferred: "One phone missed a set of jumps and took them from another phone by clock time and cross-correlation.",
  setup_trimmed_by_time: "A start or end jump marker was missing, so the first or last 60 s of the recording was treated as set-up.",
  window_split_by_stops: "An early or late window was put together from clean stretches around stops.",
  ct_known_bias: "Contact time reads about 15 ms short of a force plate with this method (Falbriard 2018); no correction is applied.",
  outside_validated_speed: "The matched speed is outside the method's validated range (contact time 10 to 20 km/h, foot angles 8 to 16 km/h).",
};

export const caveatText = (code: string) => CAVEAT_TEXT[code] ?? code.replace(/_/g, " ");

export const isContract = (a: Analysis | undefined | null) => !!a?.contract && KNOWN_CONTRACTS.includes(a.contract);

export const metricMap = (ms: Metric[] | undefined) => new Map((ms ?? []).map((m) => [m.id, m]));

/** "contact_time_ms.late_vs_early.left" -> { quantity, scope, side } */
export function parseId(id: string) {
  const [quantity, scope, side] = id.split(".");
  return { quantity, scope, side };
}

const QUANTITY_LABEL: Record<string, string> = {
  cadence_spm: "Cadence",
  contact_time_ms: "Contact time",
  contact_time_asymmetry: "Asymmetry",
  foot_strike_angle_deg: "Foot strike",
  preactivation_angle_deg: "Pre-landing angle",
  hr_mean_bpm: "Heart rate",
  hr_max_bpm: "Max heart rate",
  hr_drift_bpm_per_min: "HR drift",
  stride_time_ms: "Stride time",
  stride_time_cv: "Stride variability",
  swing_time_ms: "Swing time",
  running_min: "Running time",
  steady_running_min: "Steady running",
  stops_count: "Stops",
};

export const quantityLabel = (idOrQuantity: string) => {
  const q = parseId(idOrQuantity).quantity;
  return QUANTITY_LABEL[q] ?? q.replace(/_/g, " ");
};

/** Short label for tiles: quantity plus side when it is one foot. */
export const shortMetricLabel = (m: Metric) => {
  const { side } = parseId(m.id);
  return `${quantityLabel(m.id)}${side === "left" ? " · L" : side === "right" ? " · R" : ""}`;
};

/** Value for display, or a reason when there is none. */
export const metricText = (m: Metric | undefined) => {
  if (!m) return "–";
  if (m.value === null) return m.status === "not_valid" ? "n/a" : "–";
  return String(m.value);
};

export const signed = (m: Metric | undefined) => {
  if (!m || m.value === null) return metricText(m);
  return `${m.value > 0 ? "+" : ""}${m.value}`;
};

export interface Comparison {
  key: string;            // quantity.side
  quantity: string;
  side: string;
  change?: Metric;
  early?: Metric;
  late?: Metric;
}

/** Group early, late and late_vs_early metrics by quantity and side (contract section 4.7). */
export function earlyLate(ms: Metric[] | undefined): Comparison[] {
  const out = new Map<string, Comparison>();
  for (const m of ms ?? []) {
    const { quantity, scope, side } = parseId(m.id);
    if (!["early", "late", "late_vs_early"].includes(scope)) continue;
    const key = `${quantity}.${side}`;
    const c = out.get(key) ?? { key, quantity, side };
    if (scope === "early") c.early = m;
    else if (scope === "late") c.late = m;
    else c.change = m;
    out.set(key, c);
  }
  return [...out.values()];
}

const FIGURE_LABEL: Record<string, string> = {
  hr_bpm: "Heart rate",
  cadence_spm: "Cadence",
  contact_time_ms: "Contact time",
  contact_time_asymmetry_pct: "Asymmetry (right vs left)",
};

/** Plottable figures ({t_s, values, unit}); contact time per foot is grouped into one chart. */
export function chartGroups(figs: Analysis["figures"]): { id: string; label: string; unit: string; series: { name: string; fig: Figure }[] }[] {
  const groups = new Map<string, { id: string; label: string; unit: string; series: { name: string; fig: Figure }[] }>();
  for (const [key, val] of Object.entries(figs ?? {})) {
    const f = val as Figure;
    if (!f || !Array.isArray(f.t_s) || !Array.isArray(f.values) || f.t_s.length < 2) continue;
    const m = key.match(/^(.*?)(?:_(left|right))?$/)!;
    const base = m[1], side = m[2];
    const g = groups.get(base) ?? { id: base, label: FIGURE_LABEL[base] ?? base.replace(/_/g, " "), unit: f.unit, series: [] };
    g.series.push({ name: side ?? FIGURE_LABEL[base] ?? base, fig: f });
    groups.set(base, g);
  }
  const order = ["contact_time_ms", "contact_time_asymmetry_pct", "hr_bpm", "cadence_spm"];
  return [...groups.values()].sort((a, b) => (order.indexOf(a.id) + 99) % 99 - (order.indexOf(b.id) + 99) % 99);
}

/** Contact time for tiles: the both-feet value when there is one, else left and right side by side.
 *  Never averages the feet itself, so every number shown is one the Pipeline wrote. */
export function contactTimeTile(get: (id: string) => Metric | undefined): { text: string; unit?: string; m?: Metric } {
  const both = get("contact_time_ms.whole.both");
  const l = get("contact_time_ms.whole.left"), r = get("contact_time_ms.whole.right");
  if (both && both.value != null) return { text: String(both.value), unit: both.unit, m: both };
  if (l?.value != null || r?.value != null) return { text: `L ${l?.value ?? "–"} · R ${r?.value ?? "–"}`, unit: "ms", m: l ?? r };
  return { text: metricText(both ?? l ?? r), m: both ?? l ?? r };
}
