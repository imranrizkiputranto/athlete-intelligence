// Run notes for the Pipeline (analysis-output contract section 9). Saving reprocesses the run.
import { useState, type FormEvent } from "react";
import { api } from "../api";
import type { RunNotes, SpeedStep } from "../types";
import { Icon } from "./ui";

const EMPTY: RunNotes = { session_type: null, surface: null, phone_position: null, speed_schedule: null, notes: null };

interface Props {
  runId: string;
  current: RunNotes | null | undefined;
  onSaved: () => void;
}

export default function RunNotesForm({ runId, current, onSaved }: Props) {
  const [n, setN] = useState<RunNotes>({ ...EMPTY, ...(current ?? {}) });
  const [steps, setSteps] = useState<SpeedStep[]>(current?.speed_schedule ?? []);
  const [state, setState] = useState<"idle" | "saving" | "saved" | { error: string }>("idle");

  const set = (k: keyof RunNotes, v: string) => setN((o) => ({ ...o, [k]: v === "" ? null : v }));
  const setStep = (i: number, k: keyof SpeedStep, v: string) =>
    setSteps((ss) => ss.map((s, j) => (j === i ? { ...s, [k]: k === "label" ? v || null : v === "" ? null : Number(v) } : s)));
  const addStep = () => setSteps((ss) => {
    const last = ss[ss.length - 1];
    return [...ss, { from_min: last?.to_min ?? 0, to_min: (last?.to_min ?? 0) + 5, speed_kmh: last?.speed_kmh ?? 10, incline_pct: null, label: null }];
  });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setState("saving");
    try {
      const schedule = n.surface === "treadmill" && steps.length ? steps : null;
      await api.setNotes(runId, { ...n, speed_schedule: schedule });
      setState("saved");
      onSaved();
    } catch (err) {
      setState({ error: (err as Error).message });
    }
  }

  return (
    <form className="card stack" onSubmit={submit} aria-labelledby="notes-title">
      <div className="stack-sm">
        <span className="label"><b>Run notes</b> · sent to the pipeline</span>
        <h2 id="notes-title" className="display" style={{ fontSize: 44 }}>The session<span className="dim">as you ran it</span></h2>
        <p className="small muted">The pipeline uses these to split the run and match early vs late at the same pace. Saving re-analyses the run.</p>
      </div>
      <div className="grid-2" style={{ gap: 12 }}>
        <label className="field">
          <span className="label">Session</span>
          <input className="input" value={n.session_type ?? ""} onChange={(e) => set("session_type", e.target.value)} placeholder="e.g. threshold 2x15" maxLength={120} />
        </label>
        <label className="field">
          <span className="label">Surface</span>
          <select className="input" value={n.surface ?? ""} onChange={(e) => set("surface", e.target.value)}>
            <option value="">Not set</option>
            <option value="treadmill">Treadmill</option>
            <option value="outdoor">Outdoor</option>
          </select>
        </label>
      </div>
      <label className="field">
        <span className="label">Phone position (if the phone recorded movement)</span>
        <input className="input" value={n.phone_position ?? ""} onChange={(e) => set("phone_position", e.target.value)} placeholder="e.g. right thigh pocket (compression shorts)" maxLength={120} />
      </label>

      {n.surface === "treadmill" && (
        <fieldset className="stack-sm" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="label" style={{ marginBottom: 8 }}>Treadmill speed schedule</legend>
          {steps.length === 0 && <p className="small muted">Add each block (warm-up, reps, recoveries) with its speed, so early and late are compared at the same speed.</p>}
          {steps.map((s, i) => (
            <div key={i} className="row" style={{ gap: 8, alignItems: "end" }}>
              <label className="field" style={{ width: 84 }}><span className="label">From min</span>
                <input className="input" type="number" step="0.5" min={0} value={s.from_min} onChange={(e) => setStep(i, "from_min", e.target.value)} /></label>
              <label className="field" style={{ width: 84 }}><span className="label">To min</span>
                <input className="input" type="number" step="0.5" min={0} value={s.to_min} onChange={(e) => setStep(i, "to_min", e.target.value)} /></label>
              <label className="field" style={{ width: 92 }}><span className="label">km/h</span>
                <input className="input" type="number" step="0.1" min={0} value={s.speed_kmh} onChange={(e) => setStep(i, "speed_kmh", e.target.value)} /></label>
              <label className="field" style={{ flex: 1, minWidth: 120 }}><span className="label">Label</span>
                <input className="input" value={s.label ?? ""} onChange={(e) => setStep(i, "label", e.target.value)} placeholder="rep 1" /></label>
              <button type="button" className="btn btn--sm btn--ghost" aria-label={`Remove block ${i + 1}`} onClick={() => setSteps((ss) => ss.filter((_, j) => j !== i))}>Remove</button>
            </div>
          ))}
          <button type="button" className="btn btn--sm" style={{ justifySelf: "start" }} onClick={addStep}>Add block</button>
        </fieldset>
      )}

      <label className="field">
        <span className="label">Notes</span>
        <textarea className="input" rows={2} value={n.notes ?? ""} onChange={(e) => set("notes", e.target.value)} placeholder="Optional: how it felt, jumps done, anything unusual" maxLength={2000} />
      </label>
      <div className="row">
        <button type="submit" className="btn btn--primary" disabled={state === "saving"}><Icon.refresh /> Save and re-analyse</button>
        {state === "saved" && <span className="label" role="status">Saved · re-analysing</span>}
        {typeof state === "object" && <span className="small" role="alert">{state.error}</span>}
      </div>
    </form>
  );
}
