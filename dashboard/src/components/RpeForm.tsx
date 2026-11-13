import { useState, type FormEvent } from "react";
import { api } from "../api";
import type { Rpe } from "../types";

// CR-10 anchors for session RPE (Foster's session RPE, as used for RQ3).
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
  const [state, setState] = useState<"idle" | "saving" | "saved" | string>("idle");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setState("saving");
    try {
      await api.setRpe(runId, { rpe, duration_min: minutes ? Number(minutes) : null, note: note || null });
      setState("saved");
      onSaved();
    } catch (err) {
      setState((err as Error).message);
    }
  }

  return (
    <form className="card stack-sm" onSubmit={submit}>
      <h2>How hard was it?</h2>
      <label>
        Session RPE: <strong>{rpe}</strong> <span className="muted">{ANCHORS[rpe]}</span>
        <input type="range" min={0} max={10} step={1} value={rpe} onChange={(e) => setRpe(Number(e.target.value))} />
      </label>
      <label>
        Minutes
        <input type="number" min={1} max={600} value={minutes} onChange={(e) => setMinutes(e.target.value)} />
      </label>
      <label>
        Note
        <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional" />
      </label>
      <button type="submit" disabled={state === "saving"}>{current ? "Update" : "Save"}</button>
      {current?.session_load != null && <p className="muted small">Session load: {current.session_load} (RPE × minutes)</p>}
      {state === "saved" && <p className="ok small">Saved.</p>}
      {!["idle", "saving", "saved"].includes(state) && <p className="error small">{state}</p>}
    </form>
  );
}
