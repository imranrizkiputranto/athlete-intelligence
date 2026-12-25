import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { STATIC } from "../config";
import snapshot from "../snapshot.json";
import { Icon, SectionHeader, Sparkline, Stat, StatusBadge, useReveal } from "../components/ui";
import { metricText, quantityLabel, shortMetricLabel, signed } from "../contract";
import { fmtClock, fmtDay, fmtDuration, fmtPct } from "../format";
import type { CardSummary, EvalSummary, Metric, Run } from "../types";

// Facts on this page come from the project log, docs/decisions.md and the bench tests
// in docs/worklog.md. Every number shown in a stat is live from the server.

const STEPS = [
  { title: "Record", tag: "iPhone · Sensor Logger · 100 Hz", body: "Two iPhone 16 Pro in armbands laced to the shoes record acceleration and rotation 100 times a second. An iPhone 13 in the thigh pocket records heart rate from a COROS strap over Bluetooth." },
  { title: "Stream", tag: "HTTPS · 1 s batches · key per phone", body: "Each phone sends its data every second over mobile data. A full copy stays on the phone as a backup." },
  { title: "Store", tag: "Railway · FastAPI · MongoDB", body: "Every batch is stored as received and logged. When the phones go quiet for two minutes, the server rebuilds each recording and groups the three phones into one run." },
  { title: "Analyse", tag: "Python pipeline", body: "Three jumps at the start and end align both feet with heart rate. Contact time per foot, left vs right asymmetry, cadence and heart-rate drift are compared early vs late at matched pace." },
  { title: "Explain", tag: "LLM · numbers checked", body: "Only computed metrics reach the LLM. Every number in its answer is matched back against the data." },
  { title: "Rate", tag: "Session RPE", body: "After each run, effort from 0 to 10. RPE × minutes gives the session load the objective markers are compared with." },
];

const CHECKS = ["Rebuilding each phone's stream", "Aligning feet and heart rate on the jumps", "Finding contact time at both feet", "Comparing early vs late at matched pace", "Checking every number"];

const FLOW = [
  ["Phones ×3", "iPhone 16 Pro ×2 · iPhone 13 · COROS", "Sense"],
  ["HTTP Push", "HTTPS · key per phone · 1 s", "Transfer"],
  ["FastAPI", "Python API on Railway", "Server"],
  ["Storage", "Volume + MongoDB", "Store"],
  ["Pipeline", "Metrics JSON", "Analyse"],
  ["LLM + dashboard", "OpenRouter · React", "Explain"],
];

const LAYERS = [
  ["Application", "HTTPS POST of JSON batches; REST API for the dashboard", "Sensor Logger's built-in push: one small acknowledged request per second, no broker to run"],
  ["Transport", "TCP with TLS", "Ordered, acknowledged and encrypted delivery over mobile networks"],
  ["Network", "IP over mobile data to a public HTTPS endpoint", "The gym has no Wi-Fi; Railway terminates HTTPS in front of the API"],
  ["Link / physical", "Mobile data (4G or 5G); Bluetooth LE from the strap to the HR phone", "The phones already carry both radios, so the runner wears no extra hardware"],
  ["On the phone", "Core Motion at about 100 Hz", "The highest rate iOS gives apps; the gait method was validated at 500 Hz, a stated limitation"],
];

const RQS = [
  { id: "RQ1", q: "Can phones strapped to the feet (about 100 Hz) measure cadence and ground contact time well enough for within-run analysis?" },
  { id: "RQ2", q: "Within a run, do contact time and left vs right asymmetry rise towards the end, and do they move with heart-rate drift?" },
  { id: "RQ3", q: "Do the objective fatigue markers agree with how hard the runner rated the session?" },
  { id: "RQ4", q: "Can an LLM explain the computed metrics accurately and usefully?" },
  { id: "RQ5", q: "Does the system collect, transfer, store and process the data reliably and automatically?" },
];

const pickChange = (ch: Metric[] | undefined) =>
  ch?.find((m) => m.id.startsWith("contact_time_ms.") && m.value != null)
  ?? ch?.find((m) => m.id.startsWith("hr_mean_bpm.") && m.value != null)
  ?? ch?.find((m) => m.value != null);
const head = (s: CardSummary | null | undefined, id: string) => s?.headline?.find((m) => m.id === id);
const change = (s: CardSummary | null | undefined, prefix: string) => s?.changes?.find((m) => m.id.startsWith(prefix) && m.value != null);

function Phone({ run }: { run: Run | null | undefined }) {
  const s = run?.summary;
  const main = pickChange(s?.changes);
  const tiles = [head(s, "cadence_spm.whole.both"), head(s, "hr_mean_bpm.whole.both")].filter(Boolean) as Metric[];
  return (
    <div className="phone" aria-label="Latest session">
      <div className="screen">
        <div className="row between">
          <span className="label live"><i aria-hidden="true" />Latest session</span>
          {run && <StatusBadge status={run.status} />}
        </div>
        {run === undefined && <p className="muted small">Connecting…</p>}
        {run === null && <p className="muted small">No runs yet. The first sync appears here within seconds.</p>}
        {run && (
          <>
            <div>
              <p className="display" style={{ fontSize: 34 }}>{fmtDay(run.started_at ?? run.created_at)}</p>
              <p className="label">{s?.session ?? "Session"} · {fmtClock(s?.duration_min != null ? s.duration_min * 60 : null)}</p>
            </div>
            {main && (
              <div className="tile tile--accent">
                <span className="label">{shortMetricLabel(main)} · late vs early</span>
                <span className="big">{signed(main)}<span className="unit">{main.unit}</span></span>
              </div>
            )}
            <div className="screen-grid">
              {tiles.map((m) => (
                <div className="tile" key={m.id}>
                  <span className="label">{shortMetricLabel(m)}</span>
                  <span className="big">{metricText(m)}<span className="unit">{m.unit}</span></span>
                </div>
              ))}
            </div>
            {s?.spark && (
              <div className="tile">
                <span className="label">{quantityLabel(s.spark.id)} · {s.spark.unit}</span>
                <Sparkline values={s.spark.values} label={`${quantityLabel(s.spark.id)} over the run`} />
              </div>
            )}
            {s?.legacy && <p className="small muted">Old analysis format: re-analyse this run.</p>}
            <Link to={`/runs/${run.id}`} className="btn btn--sm" style={{ marginTop: "auto" }}>Open session <Icon.arrowRight /></Link>
          </>
        )}
      </div>
    </div>
  );
}

const CONF: Record<string, string> = { high: "badge--live", moderate: "badge--progress", low: "badge--soon" };

/** Githolt-style check: ticks through the analysis steps when scrolled into view, then shows the top finding. */
function Verdict({ run }: { run: Run | null | undefined }) {
  const ref = useRef<HTMLDivElement>(null);
  const [done, setDone] = useState(0);
  const [play, setPlay] = useState(0);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) { setDone(CHECKS.length + 1); return; }
    let timers: number[] = [];
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      setDone(0);
      timers = Array.from({ length: CHECKS.length + 1 }, (_, i) => window.setTimeout(() => setDone(i + 1), 550 * (i + 1)));
    }, { threshold: 0.4 });
    io.observe(el);
    return () => { io.disconnect(); timers.forEach(clearTimeout); };
  }, [play]);

  const s = run?.summary;
  const main = pickChange(s?.changes);
  const f = s?.top_finding;
  const shown = done > CHECKS.length;

  return (
    <div className="card verdict" ref={ref}>
      <div className="verdict-steps">
        <span className="label">Checking {run ? fmtDay(run.started_at ?? run.created_at) : "the latest run"}</span>
        <ul className="checks">
          {CHECKS.map((c, i) => (
            <li key={c} className={done > i ? "done" : ""}><span className="tick" aria-hidden="true">{done > i ? "✓" : ""}</span>{c}</li>
          ))}
        </ul>
        <button type="button" className="btn btn--sm btn--ghost" style={{ justifySelf: "start" }} onClick={() => setPlay((p) => p + 1)}>
          <Icon.refresh /> Replay
        </button>
      </div>
      <div className={`verdict-out fade${shown ? " in" : ""}`} aria-live="polite">
        <div className="row between">
          <span className="label">Top finding · late vs early</span>
          {s?.source === "fixture" && <span className="badge badge--soon">Example data</span>}
        </div>
        {main ? (
          <h3 className="display">{quantityLabel(main.id)} {signed(main)} {main.unit}<span className="dim">late vs early</span></h3>
        ) : (
          <h3 className="display">No comparison yet<span className="dim">Waiting for a steady run</span></h3>
        )}
        {f && (
          <div className="stack-sm" style={{ gap: 8 }}>
            <p className="lead" style={{ fontSize: 17 }}>{f.text}</p>
            <span className={`badge ${CONF[f.confidence] ?? ""}`} style={{ justifySelf: "start" }}>{f.confidence} confidence</span>
          </div>
        )}
        <div className="verdict-stats">
          <Stat label="Cadence" value={signed(change(s, "cadence_spm.late_vs_early"))} unit={change(s, "cadence_spm.late_vs_early")?.unit} sub="late vs early" />
          <Stat label="Heart rate" value={signed(change(s, "hr_mean_bpm.late_vs_early"))} unit={change(s, "hr_mean_bpm.late_vs_early")?.unit} sub="late vs early" />
          <Stat label="HR drift" value={metricText(head(s, "hr_drift_bpm_per_min.steady.both"))} unit={head(s, "hr_drift_bpm_per_min.steady.both")?.unit} sub="steady running" />
        </div>
        {run && <Link to={`/runs/${run.id}`} className="btn btn--primary" style={{ justifySelf: "start" }}>Read the full session <Icon.arrowRight /></Link>}
      </div>
    </div>
  );
}

export default function Home() {
  const [s, setS] = useState<EvalSummary | null>(null);
  const [latest, setLatest] = useState<Run | null | undefined>(undefined);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    api.summary().then(setS).catch(() => setOffline(true));
    api.runs().then((rs) => setLatest(rs[0] ?? null)).catch(() => setLatest(null));
  }, []);
  useReveal([s, latest]);

  const ex = s?.explanations;
  const verifiedRate = ex && ex.numbers_checked ? 1 - ex.numbers_unmatched / ex.numbers_checked : null;

  return (
    <div className="wrap">
      {/* ---------------------------------------------------------------- hero */}
      <section className="hero" aria-labelledby="hero-title">
        <div>
          <h1 id="hero-title" className="display">Measure the fade.<span className="dim">Not just the pace.</span></h1>
          <p className="lead">
            Two phones on the feet and a heart-rate strap stream every run to the server as it happens. A pipeline
            measures how contact time, left vs right balance and heart rate change as the runner tires, and an LLM
            explains the result, with every number checked against the data.
          </p>
          <div className="row">
            <Link to="/runs" className="btn btn--primary">View training <Icon.arrowRight /></Link>
            <a href="#how" className="btn btn--ghost">How it works</a>
          </div>
          {offline && <p className="label" style={{ marginTop: 16 }}>{STATIC ? "Saved numbers could not be loaded" : "Server offline: live numbers unavailable"}</p>}
          {STATIC && <p className="label" style={{ marginTop: 16 }}>Read-only copy, saved {fmtDay(snapshot.saved_at)}. The recording system no longer needs to be running.</p>}
        </div>
        <Phone run={latest} />
      </section>

      {/* ---------------------------------------------------------------- stats strip */}
      <section className="strip" aria-label={STATIC ? "System numbers when this copy was saved" : "Live system numbers"}>
        <div className="statline">
          <Stat label="Runs recorded" value={s?.runs.total ?? "–"} />
          <Stat label="Uploads accepted" value={fmtPct(s?.uploads.success_rate)} />
          <Stat label="Numbers verified" value={ex?.numbers_checked ?? "–"} sub={verifiedRate != null ? `${fmtPct(verifiedRate)} found in the data` : undefined} />
          <Stat label="Upload to result" value={fmtDuration(s?.runs.median_upload_to_processed_s)} />
        </div>
      </section>

      {/* ---------------------------------------------------------------- how it works */}
      <section className="section reveal" id="how" aria-labelledby="how-title">
        <div className="how">
          <div className="how-visual">
            <SectionHeader n="01" label="How it works" title="Six stages." dim="One trusted sentence." id="how-title">
              Deterministic where it must be, generative only at the end. Each stage is separately inspectable.
            </SectionHeader>
          </div>
          <ol className="steps">
            {STEPS.map((st, i) => (
              <li key={st.title} className="step">
                <span className="step-n">{String(i + 1).padStart(2, "0")}</span>
                <div>
                  <h3>{st.title}</h3>
                  <p className="muted small">{st.body}</p>
                  <span className="chip tag">{st.tag}</span>
                </div>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* ---------------------------------------------------------------- verdict */}
      <section className="section reveal" aria-labelledby="check-title">
        <SectionHeader n="02" label="Check a run" title="Did the stride fade?" dim="The data answers." id="check-title">
          Contact time is the steadiest fatigue marker: it rose in 17 of 20 fatigue studies with significant results (Apte et al., 2021).
        </SectionHeader>
        <Verdict run={latest} />
      </section>

      {/* ---------------------------------------------------------------- evaluation */}
      <section className="section reveal" id="evaluation" aria-labelledby="eval-title">
        <SectionHeader n="03" label="Evaluation" title="Five questions." dim="Measured, not claimed." id="eval-title" />
        <div className="rows">
          {RQS.map((r) => (
            <div key={r.id} className="list-row">
              <span className="rq-id">{r.id}</span>
              <p>{r.q}</p>
            </div>
          ))}
        </div>
        <div className="row" style={{ marginTop: 24 }}>
          <Link to="/system" className="btn btn--sm">System log <Icon.arrowUpRight /></Link>
        </div>
      </section>

      {/* ---------------------------------------------------------------- architecture */}
      <section className="section reveal" id="architecture" aria-labelledby="arch-title">
        <SectionHeader n="04" label="Architecture" title="Every link." dim="Justified." id="arch-title">
          Raw batches are kept as compressed files on the server's volume; the database holds records, never raw samples. Only computed metrics are sent to the LLM.
        </SectionHeader>
        <div className="flow" role="list" aria-label="Data flow">
          {FLOW.map(([name, sub, stage]) => (
            <div key={name} className="flow-node" role="listitem">
              <span className="label">{stage}</span>
              <strong>{name}</strong>
              <span className="small subtle">{sub}</span>
            </div>
          ))}
        </div>
        <div className="table-wrap" style={{ marginTop: 24 }}>
          <table className="log layers">
            <caption className="sr-only">Protocol stack and why each layer was chosen</caption>
            <thead><tr><th>Layer</th><th>Choice</th><th>Why</th></tr></thead>
            <tbody>
              {LAYERS.map(([layer, choice, why]) => (
                <tr key={layer}><td><strong>{layer}</strong></td><td>{choice}</td><td className="muted">{why}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* ---------------------------------------------------------------- about */}
      <section className="section reveal" id="about" aria-labelledby="about-title">
        <div className="how">
          <SectionHeader n="05" label="About" title="Built end to end." dim="Run by the builder." id="about-title" />
          <div className="stack">
            <p className="lead">
              Athlete Intelligence is a term project for DESE71003 Sensing and Internet of Things, MSc Cleantech Innovation, Imperial College London.
              The pipeline, server, hosting and this site were built for it, and the runner in the data is the builder. Custom foot pods
              (ESP32-C6 with an IMU) were started first and remain future work; for now, phones are the sensors.
            </p>
            <div className="card card--well stack-sm">
              <span className="label">Privacy</span>
              <p className="small muted">{STATIC
                ? "This copy holds computed results and heart-rate charts, not the raw sensor recordings, and device IDs are replaced by names such as left_foot."
                : "Raw sensor and heart-rate data are stored on the project's own server on Railway, behind a key per phone and an API key."} The LLM only sees computed metrics, and free models may log what they receive: that trade-off is part of the evaluation.</p>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
