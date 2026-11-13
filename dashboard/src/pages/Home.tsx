import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Icon, SectionHeader, Stat, StatusBadge, useReveal } from "../components/ui";
import { fmtBytes, fmtDate, fmtDuration, fmtPct, fmtSpeed } from "../format";
import type { EvalSummary } from "../types";

// Facts on this page come from the project log, repo docs/decisions.md and the
// bench tests in docs/worklog.md. Numbers in the evaluation section are live.

const STEPS = [
  { n: "01", title: "Record", tag: "500 Hz · I²C · SPI",
    body: "A pod on each shoe samples a 6-axis IMU (LSM6DSOX, ±16 g, ±2000 dps) 500 times a second and logs to a soldered 2 GB flash chip. A COROS strap records heart rate on the phone." },
  { n: "02", title: "Sync", tag: "Wi-Fi · HTTP PUT · CRC-32",
    body: "Back home, one button press uploads every unsynced run. A file is marked synced only when the server confirms its checksum, so a dropped transfer can never lose a run." },
  { n: "03", title: "Store", tag: "FastAPI · MongoDB",
    body: "Raw files stay on disk as files; MongoDB keeps the run records, metrics, effort ratings and every upload attempt, including failures." },
  { n: "04", title: "Analyse", tag: "Python pipeline",
    body: "Three jumps at the start and end align both feet with heart rate. The pipeline computes cadence, ground contact time, left-right asymmetry and heart-rate drift, early vs late in the run." },
  { n: "05", title: "Explain", tag: "LLM · numbers checked",
    body: "Only the computed metrics, never raw data, go to a language model. Every number in its answer is matched back against the data and flagged if it was not there." },
  { n: "06", title: "Rate", tag: "Session RPE",
    body: "After each run the runner rates the effort from 0 to 10. RPE × minutes gives the session load that the objective markers are compared with." },
];

const RQS = [
  { id: "RQ1", q: "Can a low-cost foot pod measure cadence and ground contact time accurately enough for running analysis?" },
  { id: "RQ2", q: "Within a run, do contact time and left vs right asymmetry rise towards the end, and do they move with heart-rate drift?" },
  { id: "RQ3", q: "Do the objective fatigue markers agree with how hard the runner rated the session?" },
  { id: "RQ4", q: "Can an LLM explain the computed metrics accurately and usefully?" },
  { id: "RQ5", q: "Does the system collect, transfer and store the data reliably and automatically?" },
];

const LAYERS = [
  ["Application", "HTTP/1.1 PUT, JSON replies; REST API for the dashboard", "Request/response with an acknowledgement per file; MQTT needs a broker and chunking for whole files"],
  ["Transport", "TCP", "Acknowledged, ordered delivery for 7 to 45 MB run files"],
  ["Network", "IPv4 on the home network (DHCP)", "Pod and server on the same LAN; HTTPS before any online hosting"],
  ["Link / physical", "Wi-Fi 802.11, 2.4 GHz", "Built into the ESP32-C6; far faster than BLE for a whole run after the session"],
  ["On the pod", "I²C to the IMU, SPI to the flash chip", "STEMMA QT cable for the IMU; soldered flash so nothing shakes loose"],
];

function LatestRun({ s }: { s: EvalSummary | null }) {
  const r = s?.latest_run;
  return (
    <div className="card" aria-live="polite">
      <div className="widget-head">
        <span className="row mono"><span className="pulse" aria-hidden="true" /> Latest session</span>
        {r && <StatusBadge status={r.status} />}
      </div>
      {!s && <p className="muted">Connecting to the server…</p>}
      {s && !r && <p className="muted">No runs yet. The first sync from a pod appears here within seconds.</p>}
      {r && (
        <>
          <p className="card-title">{fmtDate(r.started_at ?? r.created_at)}</p>
          <p className="mono subtle" style={{ marginTop: 4 }}>
            {fmtDuration(r.run?.duration_s)} · {r.pods.join(" + ") || "no pods"}
          </p>
          {r.metrics && (
            <div className="stats" style={{ marginTop: 16, gridTemplateColumns: "repeat(2, minmax(0, 1fr))" }}>
              {r.metrics.slice(0, 4).map((m, i) => (
                <Stat key={m.id} accent={i === 1} value={m.value ?? "–"} unit={m.unit} label={m.label}
                  sub={m.change_pct != null ? `late vs early ${m.change_pct > 0 ? "+" : ""}${m.change_pct}%` : undefined} />
              ))}
            </div>
          )}
          <div className="widget-foot">
            <span className="mono subtle">{r.source === "fixture" ? "Example data · pipeline not connected" : "Pipeline output"}</span>
            <Link to={`/runs/${r.id}`} className="btn btn--sm">Open run <Icon.arrowRight /></Link>
          </div>
        </>
      )}
    </div>
  );
}

export default function Home() {
  const [s, setS] = useState<EvalSummary | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    api.summary().then(setS).catch(() => setOffline(true));
  }, []);
  useReveal([s]);

  const ex = s?.explanations;
  const unmatchedRate = ex && ex.numbers_checked ? ex.numbers_unmatched / ex.numbers_checked : null;

  return (
    <div className="wrap">
      {/* ---------------------------------------------------------------- hero */}
      <section className="hero" aria-labelledby="hero-title">
        <div>
          <span className="eyebrow mono">Sensing and IoT · Imperial College London</span>
          <h1 id="hero-title"><span>Running</span> <span>Pod</span></h1>
          <p className="lead">
            Two foot pods and a heart-rate strap record every run. A pipeline measures{" "}
            <span className="mark">how my form changes as I tire</span>, and a language model explains it,
            with <span className="mark">every number checked</span> against the data.
          </p>
          <div className="row">
            <Link to="/runs" className="btn btn--primary">Open the run log <Icon.arrowRight /></Link>
            <Link to="/#how" className="btn">How it works</Link>
          </div>
        </div>
        <div className="stack-sm">
          <LatestRun s={s} />
          {offline && <p className="mono subtle">Server offline: live numbers unavailable.</p>}
        </div>
      </section>

      {/* ---------------------------------------------------------------- problem */}
      <section className="section reveal" aria-labelledby="why-title">
        <SectionHeader eyebrow="The question" title="Fatigue shows in your stride before it shows in your splits." id="why-title" />
        <div className="grid-3">
          <div className="card stack-sm">
            <span className="card-icon"><Icon.pulse /></span>
            <p className="card-title">Contact time is the steadiest marker</p>
            <p className="muted small">Across fatigue studies with significant results, ground contact time rose in 17 of 20 (Apte et al., 2021, Table 2). Cadence was far less consistent.</p>
          </div>
          <div className="card stack-sm">
            <span className="card-icon"><Icon.layers /></span>
            <p className="card-title">Watches average it away</p>
            <p className="muted small">A wrist sees one blended signal. A pod on each foot sees every step, so left vs right asymmetry and the late-run change are measurable.</p>
          </div>
          <div className="card stack-sm">
            <span className="card-icon"><Icon.shield /></span>
            <p className="card-title">Numbers need a narrator you can check</p>
            <p className="muted small">An LLM turns the metrics into plain English, but it only sees computed values, and every figure it quotes is verified against them.</p>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------------- how it works */}
      <section className="section reveal" aria-labelledby="how-title" id="how">
        <SectionHeader eyebrow="How it works" title="From a step on the pavement to a sentence you can trust." id="how-title">
          Six stages, each separately inspectable. Deterministic where it must be, generative only at the end.
        </SectionHeader>
        <ol className="steps" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {STEPS.map((st) => (
            <li key={st.n} className="card step">
              <div className="step-top">
                <span className="step-num">{st.n}</span>
                <span className="chip">{st.tag}</span>
              </div>
              <h3 className="card-title">{st.title}</h3>
              <p className="muted small">{st.body}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* ---------------------------------------------------------------- evaluation */}
      <section className="section reveal" aria-labelledby="evaluation-title" id="evaluation">
        <SectionHeader eyebrow="Evaluation" title="Measured, not claimed." id="evaluation-title">
          Five research questions. The system numbers below are live from the server's own logs.
        </SectionHeader>
        <div className="grid-2">
          <div className="card">
            <p className="mono subtle" style={{ marginBottom: 8 }}>Research questions</p>
            {RQS.map((r) => (
              <div className="rq" key={r.id}>
                <span className="chip" style={{ alignSelf: "start", justifyContent: "center" }}>{r.id}</span>
                <p className="small">{r.q}</p>
              </div>
            ))}
          </div>
          <div className="stack">
            <div className="card stack-sm">
              <p className="mono subtle">RQ5 · Collection and transfer</p>
              <div className="stats">
                <Stat accent value={fmtPct(s?.uploads.success_rate)} label="Uploads accepted"
                  sub={s ? `${s.uploads.accepted} of ${s.uploads.attempts}` : undefined} />
                <Stat value={fmtSpeed(s?.uploads.median_kbps)} label="Median upload speed" sub="server-side, first to last byte" />
                <Stat value={fmtDuration(s?.runs.median_upload_to_processed_s)} label="Upload to result" />
                <Stat value={s ? fmtBytes(s.uploads.bytes_stored) : "–"} label="Raw data stored" />
              </div>
              <p className="mono subtle">Bench test T3: 299,999 of 299,999 samples kept over 10 minutes at 500 Hz.</p>
            </div>
            <div className="card stack-sm">
              <p className="mono subtle">RQ4 · LLM explanations</p>
              <div className="stats">
                <Stat accent value={ex ? ex.numbers_checked : "–"} label="Numbers checked"
                  sub={unmatchedRate != null ? `${fmtPct(unmatchedRate)} not in the data` : undefined} />
                <Stat value={ex?.median_latency_ms != null ? (ex.median_latency_ms / 1000).toFixed(1) : "–"} unit="s" label="Median response" />
                <Stat value={ex ? `$${ex.total_cost_usd}` : "–"} label="Total model cost" />
                <Stat value={ex?.mean_usefulness ?? "–"} unit={ex?.mean_usefulness ? "/ 5" : undefined} label="Rated usefulness"
                  sub={ex ? `${ex.rated} rated` : undefined} />
              </div>
            </div>
            <Link to="/system" className="btn" style={{ justifySelf: "start" }}>Open the system log <Icon.arrowRight /></Link>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------------- architecture */}
      <section className="section reveal" aria-labelledby="architecture-title" id="architecture">
        <SectionHeader eyebrow="Architecture" title="Every link justified." id="architecture-title">
          Raw 500 Hz data stays local as files. Only records go in the database, and only computed metrics leave the laptop.
        </SectionHeader>
        <div className="flow" role="list" aria-label="Data flow">
          {[
            ["Foot pods ×2", "ESP32-C6 · IMU · 2 GB flash", "Wi-Fi · HTTP PUT"],
            ["FastAPI server", "Checks key and CRC-32", "local disk"],
            ["Storage", "Raw files + MongoDB", "Python call"],
            ["Pipeline", "Metrics JSON", "HTTPS · metrics only"],
            ["LLM (OpenRouter)", "Explanation + number check", "REST API"],
            ["This dashboard", "React · TypeScript", ""],
          ].map(([name, sub, link], i, all) => (
            <div key={name} style={{ display: "contents" }}>
              <div className="flow-node" role="listitem">
                <strong>{name}</strong>
                <span className="mono subtle">{sub}</span>
              </div>
              {i < all.length - 1 && <div className="flow-link" aria-hidden="true"><span className="mono">{link}</span></div>}
            </div>
          ))}
        </div>
        <div className="table-wrap" style={{ marginTop: 32 }}>
          <table className="layers">
            <caption className="sr-only">Protocol stack and why each layer was chosen</caption>
            <thead><tr><th className="mono subtle">Layer</th><th className="mono subtle">Choice</th><th className="mono subtle">Why</th></tr></thead>
            <tbody>
              {LAYERS.map(([layer, choice, why]) => (
                <tr key={layer}><th scope="row">{layer}</th><td>{choice}</td><td className="muted">{why}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* ---------------------------------------------------------------- about */}
      <section className="section reveal" aria-labelledby="about-title" id="about">
        <SectionHeader eyebrow="About" title="A term project, built end to end." id="about-title" />
        <div className="grid-2">
          <div className="stack-sm">
            <p className="muted">
              Running Pod is my term project for DESE71003 Sensing and Internet of Things, part of the MSc in Cleantech Innovation
              at Imperial College London. The pods, firmware, enclosure, pipeline, server and this dashboard were all built for it,
              and I am the runner in the data.
            </p>
            <p className="muted">
              Parts of the code were written with AI assistance; every decision and test is recorded in the repository.
            </p>
          </div>
          <div className="card card--well stack-sm">
            <p className="mono subtle">Privacy</p>
            <p className="small">Raw sensor and heart-rate files never leave the local server. Language models only see computed metrics, and free models may log what they are sent: that trade-off is part of the evaluation.</p>
          </div>
        </div>
      </section>
    </div>
  );
}
