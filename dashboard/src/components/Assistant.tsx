// Run assistant (RQ4), after the "Ask me anything" pattern in Imran's design system.
// Since 2 Dec (CTI-15) it opens with the run overview: written by the server when the run is
// processed and stored, so a visit reads it instead of calling the model again. If none is
// stored for the current analysis (no key on the server then, or it failed), the page asks once.
// Follow-up questions call the real model; the reply streams in word by word once it arrives.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api } from "../api";
import { READ_ONLY, STATIC } from "../config";
import type { Explanation, Question } from "../types";
import { Icon, Spark } from "./ui";

const STEP_MS = 650;
const WORD_MS = 32;
const STEPS = [
  "Reading this run's computed metrics",
  "Leaving out raw data and time series",
  "Asking a free model via OpenRouter",
  "Checking every number against the data",
];
const WAIT_STEP = 2; // stays active until the model replies

const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

type Turn = {
  key: string;
  question: string;
  status: "thinking" | "streaming" | "done" | "error" | "resting";
  step: number;
  thoughtS?: number;
  words?: number;
  exp?: Explanation;
  error?: string;
};

/** Inline **bold** only; everything else is plain text (no HTML from the model is trusted). */
function inline(text: string, key: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4
      ? <strong key={`${key}-${i}`}>{part.slice(2, -2)}</strong>
      : part);
}

/** The small Markdown subset the prompt asks for (overview-v0.2): "## " headings, "- " bullets,
 *  paragraphs. Rendered as React elements, never as HTML, so a reply cannot inject markup. */
export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let para: string[] = [];
  let list: string[] = [];
  const flush = () => {
    if (para.length) { blocks.push(<p key={`p${blocks.length}`}>{inline(para.join(" "), `p${blocks.length}`)}</p>); para = []; }
    if (list.length) {
      const k = `l${blocks.length}`;
      blocks.push(<ul key={k}>{list.map((li, i) => <li key={i}>{inline(li, `${k}-${i}`)}</li>)}</ul>);
      list = [];
    }
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const h = line.match(/^#{1,4}\s+(.*)$/);
    if (h) { flush(); blocks.push(<h4 key={`h${blocks.length}`}>{inline(h[1], `h${blocks.length}`)}</h4>); continue; }
    const b = line.match(/^[-*•]\s+(.*)$/);
    if (b) { if (para.length) flush(); list.push(b[1]); continue; }
    if (!line) { flush(); continue; }
    if (list.length) flush();
    para.push(line);
  }
  flush();
  return <div className="a-text a-md">{blocks}</div>;
}

/** A reply as formatted text. Every number is still checked (Meta shows the count); the numbers
 *  are no longer highlighted in the text (Imran, 2 Dec). */
function Checked({ e }: { e: Explanation }) {
  return <Markdown text={e.text ?? ""} />;
}

function Thinking({ turn }: { turn: Turn }) {
  const [open, setOpen] = useState(false);
  const done = turn.status !== "thinking";
  const expanded = !done || open;
  return (
    <div className="think">
      <button type="button" className="think-toggle" aria-expanded={expanded} onClick={() => done && setOpen((o) => !o)}>
        {done ? <span>Thought for {turn.thoughtS ?? 1}s</span> : <span className={reducedMotion() ? "" : "shimmer"}>Thinking…</span>}
        <Icon.chevron />
      </button>
      {expanded && (
        <ul className="think-steps">
          {STEPS.slice(0, (turn.status === "resting" ? 1 : STEPS.length)).map((s, i) => {
            const state = done || i < turn.step ? "done" : i === turn.step ? "active" : "todo";
            return (
              <li key={s}><span className={`dot dot--${state}`} aria-hidden="true" />{s}{state === "active" ? "…" : ""}</li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function Meta({ e, onRated }: { e: Explanation; onRated: () => void }) {
  const nc = e.number_check;
  const [rating, setRating] = useState(e.rating?.usefulness ?? null);
  return (
    <div className="stack-sm fade-up" style={{ gap: 10 }}>
      <div className="a-meta">
        {nc && (
          <span className={`badge ${nc.unmatched === 0 ? (nc.rounded ? "badge--progress" : "badge--live") : "badge--bad"}`}>
            {nc.total - nc.unmatched} of {nc.total} numbers found{nc.rounded ? ` · ${nc.rounded} rounded` : ""}
          </span>
        )}
        <span className="chip">{e.model ?? e.model_requested}</span>
        {e.latency_ms != null && <span className="label">{(e.latency_ms / 1000).toFixed(1)} s · ${e.cost_usd ?? 0}</span>}
      </div>
      {!READ_ONLY && <div className="row" style={{ gap: 6 }}>
        <span className="label">{rating ? "You rated this" : "Useful?"}</span>
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} type="button" className="chip" aria-pressed={rating === n} aria-label={`Rate ${n} out of 5`}
            onClick={() => api.rate(e.id, n, null).then(() => { setRating(n); onRated(); })}>{n}</button>
        ))}
      </div>}
      <p className="label">AI wording of the pipeline's results. It can make mistakes; every number in it is checked against this run's data and the cited sources.</p>
    </div>
  );
}

interface Props {
  runId: string;
  hasAnalysis: boolean;
  history: Explanation[];
  onChange: () => void;
  /** Overview stored for the current analysis, if any. */
  overview?: Explanation;
  /** The server is probably still writing the overview (run processed moments ago): wait, don't ask. */
  overviewPending?: boolean;
}

// What the runner sees as their question. The server sends the full preset text to the model
// (llm.PRESET_QUESTIONS); the page shows this short form (Imran, 2 Dec).
const OVERVIEW_LABEL = "Explain this session to me";
const shortQuestion = (e: Explanation) =>
  e.question_id === "overview" || e.question_id === "explain" ? OVERVIEW_LABEL
    : CHIP_LABELS[e.question_id ?? ""] ?? e.question ?? OVERVIEW_LABEL;

export default function Assistant({ runId, hasAnalysis, history, onChange, overview, overviewPending }: Props) {
  const [questions, setQuestions] = useState<Question[]>([]);
  const [turns, setTurns] = useState<Turn[]>(() =>
    [...history].reverse().filter((e) => (e.text || e.error) && e.question_id !== "overview").map((e) => ({
      key: e.id, question: shortQuestion(e), status: e.text ? "done" : "error",
      step: STEPS.length, thoughtS: e.latency_ms ? Math.max(1, Math.round(e.latency_ms / 1000)) : undefined,
      exp: e.text ? e : undefined, error: e.error,
    })),
  );
  const [typed, setTyped] = useState("");
  const timers = useRef<number[]>([]);
  const busy = turns.some((t) => t.status === "thinking" || t.status === "streaming");

  useEffect(() => { if (!STATIC) api.questions().then(setQuestions).catch(() => setQuestions([])); }, []);

  // The overview is its own block at the top. Ask for it only when none is stored and the server
  // is not about to store one.
  const [ov, setOv] = useState<Turn | null>(() => overview
    ? { key: overview.id, question: OVERVIEW_LABEL, status: "done", step: STEPS.length, exp: overview,
        thoughtS: overview.latency_ms ? Math.max(1, Math.round(overview.latency_ms / 1000)) : undefined }
    : null);
  useEffect(() => {
    if (overview) setOv((t) => (t?.exp?.id === overview.id ? t : { key: overview.id, question: OVERVIEW_LABEL, status: "done", step: STEPS.length, exp: overview }));
  }, [overview]);
  const asked = useRef(false);
  useEffect(() => {
    // Read-only build: visitors cannot (re)write the stored overview (the API refuses it).
    if (READ_ONLY || !hasAnalysis || overview || overviewPending || asked.current) return;
    asked.current = true;
    void ask({ id: "overview", text: OVERVIEW_LABEL }, true);
  }, [hasAnalysis, overview, overviewPending]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => timers.current.forEach((t) => clearInterval(t)), []);

  async function ask(q: Question, isOverview = false) {
    const key = `t${Date.now()}`;
    const t0 = performance.now();
    // Both the overview block and the follow-up turns use the same update path.
    const upd = (f: (t: Turn) => Turn) => (isOverview
      ? setOv((t) => (t && t.key === key ? f(t) : t))
      : setTurns((ts) => ts.map((t) => (t.key === key ? f(t) : t))));
    const patch = (_k: string, p: Partial<Turn>) => upd((t) => ({ ...t, ...p }));
    const first: Turn = { key, question: isOverview ? OVERVIEW_LABEL : CHIP_LABELS[q.id] ?? q.text, status: "thinking", step: 0 };
    if (isOverview) setOv(first); else setTurns((ts) => [...ts, first]);
    const stepTimer = window.setInterval(() => {
      upd((t) => (t.status === "thinking" && t.step < WAIT_STEP ? { ...t, step: t.step + 1 } : t));
    }, STEP_MS);
    timers.current.push(stepTimer);
    try {
      const exp = await api.explain(runId, q.id);
      clearInterval(stepTimer);
      const thoughtS = Math.max(1, Math.round((performance.now() - t0) / 1000));
      patch(key, { step: STEPS.length - 1 });
      await new Promise((r) => setTimeout(r, reducedMotion() ? 0 : 250));
      const total = (exp.text ?? "").split(/\s+/).length;
      if (reducedMotion()) {
        patch(key, { status: "done", thoughtS, exp, words: total });
      } else {
        patch(key, { status: "streaming", thoughtS, exp, words: 0 });
        const streamTimer = window.setInterval(() => {
          upd((t) => {
            const words = (t.words ?? 0) + 1;
            if (words >= total) { clearInterval(streamTimer); return { ...t, words: total, status: "done" }; }
            return { ...t, words };
          });
        }, WORD_MS);
        timers.current.push(streamTimer);
      }
      onChange();
    } catch (err) {
      clearInterval(stepTimer);
      patch(key, { status: "error", error: (err as Error).message, thoughtS: Math.round((performance.now() - t0) / 1000) });
    }
  }

  function submitTyped(e: FormEvent) {
    e.preventDefault();
    const text = typed.trim();
    if (!text) return;
    setTyped("");
    const key = `t${Date.now()}`;
    setTurns((ts) => [...ts, { key, question: text, status: "thinking", step: 0 }]);
    window.setTimeout(() => setTurns((ts) => ts.map((t) => (t.key === key ? { ...t, status: "resting", thoughtS: 1 } : t))),
      reducedMotion() ? 300 : STEP_MS * 1.5);
  }

  const answer = (t: Turn, retry?: () => void) => {
    const words = (t.exp?.text ?? "").split(/(\s+)/);
    return (
      <div className="a-answer">
        <Thinking turn={t} />
        {t.status === "streaming" && (
          <div><Markdown text={words.slice(0, (t.words ?? 0) * 2).join("")} /><span className="caret" aria-hidden="true" /></div>
        )}
        {t.status === "done" && t.exp && (<><Checked e={t.exp} /><Meta e={t.exp} onRated={onChange} /></>)}
        {t.status === "error" && (
          <div className="resting fade-up">
            {/* The server says "LLM call failed" only when the model itself failed (routes/explain.py, 502). */}
            {(t.error ?? "").startsWith("LLM call failed")
              ? <p className="small"><strong>The model did not answer.</strong> Free models are sometimes busy; try again in a moment.</p>
              : <p className="small"><strong>The server could not answer.</strong></p>}
            <p className="label">{t.error}</p>
            {retry && <button type="button" className="btn btn--sm" onClick={retry}><Icon.refresh /> Try again</button>}
          </div>
        )}
        {t.status === "resting" && (
          <div className="resting fade-up">
            <p className="small"><strong>Free-form questions are coming soon.</strong> For now, try one of the suggested questions: each one is checked against this run's data.</p>
          </div>
        )}
      </div>
    );
  };
  const regenerate = () => ask({ id: "overview", text: OVERVIEW_LABEL }, true);
  const followUps = questions.filter((q) => q.id !== "overview");

  return (
    <section className="assistant" aria-labelledby="assistant-title">
      <header className="a-head">
        <Spark />
        <strong id="assistant-title">Run overview</strong>
        <span className="label">Written from this run's metrics and flags · guidance, not medical advice</span>
        {ov?.status === "done" && !READ_ONLY && (
          <button type="button" className="btn btn--sm btn--ghost" style={{ marginLeft: "auto" }} disabled={busy} onClick={regenerate}>
            <Icon.refresh /> Regenerate
          </button>
        )}
      </header>

      <div className="a-body">
        <div className="a-turns" aria-live="polite">
          {ov && <p className="a-user">{OVERVIEW_LABEL}</p>}
          <div className="a-row">
            <Spark />
            {ov ? answer(ov, regenerate) : (
              <p className="muted">
                {!hasAnalysis ? "This run has no analysis yet. The overview appears once the pipeline has processed it."
                  : READ_ONLY ? "No overview has been written for this run yet."
                  : "Writing the overview of this run…"}
              </p>
            )}
          </div>
          {turns.map((t) => (
            <div key={t.key} className="stack-sm" style={{ gap: 16 }}>
              <p className="a-user">{t.question}</p>
              <div className="a-row"><Spark />{answer(t)}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Static copy: nothing can answer a new question; the stored replies stay above. */}
      {!STATIC && <div className="a-foot">
        <form className="a-input" onSubmit={submitTyped}>
          <label htmlFor="a-q" className="sr-only">Ask about this run</label>
          <input id="a-q" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off"
            placeholder="Ask a follow-up…" disabled={!hasAnalysis} />
          <button type="submit" className="a-send" aria-label="Send" disabled={!hasAnalysis || !typed.trim()}><Icon.arrowUp /></button>
        </form>
        <span className="label a-chips-label">Follow-up questions</span>
        <div className="a-chips">
          {followUps.map((q, i) => (
            <button key={q.id} type="button" className="sq" style={{ animationDelay: `${i * 40}ms` }}
              disabled={!hasAnalysis || busy} onClick={() => ask(q)}>
              <Icon.spark />{CHIP_LABELS[q.id] ?? q.text}
            </button>
          ))}
        </div>
      </div>}
    </section>
  );
}

const CHIP_LABELS: Record<string, string> = {
  late_change: "What changed late in the run?",
  next_session: "What should my next session be?",
};
