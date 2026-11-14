// Run assistant (RQ4), after the "Ask me anything" pattern in Imran's design system.
// Suggested questions call the real model through the server; the thinking steps
// track the real request, and the reply streams in word by word once it arrives.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api } from "../api";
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

/** Answer text with each number marked: highlighted if found in the data, dashed if not. */
function Checked({ e }: { e: Explanation }) {
  const text = e.text ?? "";
  const parts: ReactNode[] = [];
  let at = 0;
  (e.number_check?.numbers ?? []).forEach((n, i) => {
    parts.push(text.slice(at, n.start));
    parts.push(
      <mark key={i} className={!n.matched ? "num-bad" : n.rounded ? "num-round" : "num-ok"}
        title={!n.matched ? "Not found in this run's data" : n.rounded ? `Rounded from the data (${n.json_path}): numbers should be quoted as given` : `Found as given: ${n.json_path}`}>{n.text}</mark>,
    );
    at = n.start + n.text.length;
  });
  parts.push(text.slice(at));
  return <div className="a-text">{parts}</div>;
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
      <div className="row" style={{ gap: 6 }}>
        <span className="label">{rating ? "You rated this" : "Useful?"}</span>
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} type="button" className="chip" aria-pressed={rating === n} aria-label={`Rate ${n} out of 5`}
            onClick={() => api.rate(e.id, n, null).then(() => { setRating(n); onRated(); })}>{n}</button>
        ))}
      </div>
      <p className="label">AI wording of the pipeline's findings. It can make mistakes: amber numbers were rounded, dashed red ones were not found in the data.</p>
    </div>
  );
}

interface Props {
  runId: string;
  hasAnalysis: boolean;
  history: Explanation[];
  onChange: () => void;
}

export default function Assistant({ runId, hasAnalysis, history, onChange }: Props) {
  const [questions, setQuestions] = useState<Question[]>([]);
  const [turns, setTurns] = useState<Turn[]>(() =>
    [...history].reverse().filter((e) => e.text || e.error).map((e) => ({
      key: e.id, question: e.question ?? "Explain this session to me.", status: e.text ? "done" : "error",
      step: STEPS.length, thoughtS: e.latency_ms ? Math.max(1, Math.round(e.latency_ms / 1000)) : undefined,
      exp: e.text ? e : undefined, error: e.error,
    })),
  );
  const [typed, setTyped] = useState("");
  const timers = useRef<number[]>([]);
  const busy = turns.some((t) => t.status === "thinking" || t.status === "streaming");

  useEffect(() => { api.questions().then(setQuestions).catch(() => setQuestions([])); }, []);
  useEffect(() => () => timers.current.forEach((t) => clearInterval(t)), []);

  const patch = (key: string, p: Partial<Turn>) => setTurns((ts) => ts.map((t) => (t.key === key ? { ...t, ...p } : t)));

  async function ask(q: Question) {
    const key = `t${Date.now()}`;
    const t0 = performance.now();
    setTurns((ts) => [...ts, { key, question: q.text, status: "thinking", step: 0 }]);
    const stepTimer = window.setInterval(() => {
      setTurns((ts) => ts.map((t) => (t.key === key && t.status === "thinking" && t.step < WAIT_STEP ? { ...t, step: t.step + 1 } : t)));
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
          setTurns((ts) => ts.map((t) => {
            if (t.key !== key) return t;
            const words = (t.words ?? 0) + 1;
            if (words >= total) { clearInterval(streamTimer); return { ...t, words: total, status: "done" }; }
            return { ...t, words };
          }));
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
    window.setTimeout(() => patch(key, { status: "resting", thoughtS: 1 }), reducedMotion() ? 300 : STEP_MS * 1.5);
  }

  return (
    <section className="assistant" aria-labelledby="assistant-title">
      <header className="a-head">
        <Spark />
        <strong id="assistant-title">{turns.length ? "Ask next" : "Ask about this run"}</strong>
        <span className="label">Answers from this run's metrics</span>
      </header>

      <div className="a-body">
        <div className="a-turns" aria-live="polite">
          {turns.length === 0 && (
            <div className="a-row">
              <Spark />
              <p className="muted">
                {hasAnalysis
                  ? "Pick a question below. I only see this run's computed metrics, never the raw sensor data, and every number I quote is checked against them."
                  : "This run has no analysis yet. Questions open up once the pipeline has processed it."}
              </p>
            </div>
          )}
          {turns.map((t) => {
            const words = (t.exp?.text ?? "").split(/(\s+)/);
            return (
              <div key={t.key} className="stack-sm" style={{ gap: 16 }}>
                <p className="a-user">{t.question}</p>
                <div className="a-row">
                  <Spark />
                  <div className="a-answer">
                    <Thinking turn={t} />
                    {t.status === "streaming" && (
                      <div className="a-text">{words.slice(0, (t.words ?? 0) * 2).join("")}<span className="caret" aria-hidden="true" /></div>
                    )}
                    {t.status === "done" && t.exp && (<><Checked e={t.exp} /><Meta e={t.exp} onRated={onChange} /></>)}
                    {t.status === "error" && (
                      <div className="resting fade-up">
                        <p className="small"><strong>The model did not answer.</strong> Free models are sometimes busy; try again in a moment.</p>
                        <p className="label">{t.error}</p>
                      </div>
                    )}
                    {t.status === "resting" && (
                      <div className="resting fade-up">
                        <p className="small"><strong>Free-form questions are coming soon.</strong> For now, try one of the suggested questions: each one is checked against this run's data.</p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="a-foot">
        <form className="a-input" onSubmit={submitTyped}>
          <label htmlFor="a-q" className="sr-only">Ask about this run</label>
          <input id="a-q" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off"
            placeholder={turns.length ? "Ask a follow-up…" : "Ask about this run…"} disabled={!hasAnalysis} />
          <button type="submit" className="a-send" aria-label="Send" disabled={!hasAnalysis || !typed.trim()}><Icon.arrowUp /></button>
        </form>
        <span className="label a-chips-label">Try one of these</span>
        <div className="a-chips">
          {questions.map((q, i) => (
            <button key={q.id} type="button" className="sq" style={{ animationDelay: `${i * 40}ms` }}
              disabled={!hasAnalysis || busy} onClick={() => ask(q)}>
              <Icon.spark />{CHIP_LABELS[q.id] ?? q.text}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}

const CHIP_LABELS: Record<string, string> = {
  explain: "Explain this run",
  late_change: "What changed late in the run?",
  data_quality: "How reliable is this data?",
};
