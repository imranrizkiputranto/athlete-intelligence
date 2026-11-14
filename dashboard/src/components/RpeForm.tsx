import { useState, type FormEvent } from "react";
import { api } from "../api";
import type { Rpe } from "../types";

// Session RPE on the CR-10 scale (RQ3).
const ANCHORS: Record<number, string> = {
  0: "Rest", 1: "Very, very easy", 2: "Easy", 3: "Moderate", 4: "Somewhat hard", 5: "Hard",
  6: "Hard", 7: "Very hard", 8: "Very hard", 9: "Very hard", 10: "Maximal",
};

interface Props {
  runId: string;
  current: Rpe | null;
  defaultMinutes: number | null;
  onSaved: () => void;
}

export default function RpeForm({ runId, current, defaultMinutes, onSaved }: Props) {
  const [rpe, setRpe] = useState<number>(current?.rpe ?? 5);
  const [minutes, setMinutes] = useState<string>(String(current?.duration_min ?? defaultMinutes ?? ""));
  const [note, setNote] = useState(current?.note ?? "");
  const [state, setState] = useState<"idle" | "saving" | "saved" | { error: string }>("idle");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setState("saving");
    try {
      await api.setRpe(runId, { rpe, duration_min: minutes ? Number(minutes) : null, note: note || null });
      setState("saved");
      onSaved();
    } catch (err) {
      setState({ error: (err as Error).message });
    }
  }

  const load = minutes ? rpe * Number(minutes) : null;

  return (
    <form className="card stack" onSubmit={submit} aria-labelledby="rpe-title">
      <div className="stack-sm">
        <span className="label"><b>Effort</b> · session RPE</span>
        <h2 id="rpe-title" className="display" style={{ fontSize: 44 }}>How hard<span className="dim">did it feel?</span></h2>
      </div>
      <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="stack-sm">
        <legend className="sr-only">Session RPE from 0 to 10</legend>
        <div className="rpe-scale">
          {Array.from({ length: 11 }, (_, i) => (
            <button key={i} type="button" aria-pressed={rpe === i} aria-label={`${i}, ${ANCHORS[i]}`} onClick={() => setRpe(i)}>{i}</button>
          ))}
        </div>
        <div className="rpe-meter" aria-hidden="true" />
        <p className="label">{rpe} · {ANCHORS[rpe]}</p>
      </fieldset>
      <div className="grid-2" style={{ gap: 12 }}>
        <label className="field">
          <span className="label">Minutes</span>
          <input className="input" type="number" min={1} max={600} value={minutes} onChange={(e) => setMinutes(e.target.value)} />
        </label>
        <div className="field" style={{ display: "grid", gap: 6 }}>
          <span className="label">Session load</span>
          <span className="big">{load ?? "–"}<span className="unit">RPE × min</span></span>
        </div>
      </div>
      <label className="field">
        <span className="label">Note</span>
        <textarea className="input" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional: legs, weather, sleep…" />
      </label>
      <div className="row">
        <button type="submit" className="btn btn--primary" disabled={state === "saving"}>{current ? "Update rating" : "Save rating"}</button>
        {state === "saved" && <span className="label" role="status">Saved</span>}
        {typeof state === "object" && <span className="small" role="alert">{state.error}</span>}
      </div>
    </form>
  );
}
