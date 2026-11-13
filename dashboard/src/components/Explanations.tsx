import { useState, type ReactNode } from "react";
import { api } from "../api";
import type { Explanation } from "../types";

interface Props {
  runId: string;
  hasAnalysis: boolean;
  items: Explanation[];
  onChange: () => void;
}

/** Explanation text with each number marked: green if found in the analysis JSON, red if not. */
function Checked({ e }: { e: Explanation }) {
  const text = e.text ?? "";
  const nums = e.number_check?.numbers ?? [];
  const parts: ReactNode[] = [];
  let at = 0;
  nums.forEach((n, i) => {
    parts.push(text.slice(at, n.start));
    parts.push(
      <mark key={i} className={n.matched ? "num-ok" : "num-bad"} title={n.matched ? `JSON: ${n.json_path}` : "Not found in the analysis JSON"}>
        {n.text}
      </mark>,
    );
    at = n.start + n.text.length;
  });
  parts.push(text.slice(at));
  return <div className="explanation">{parts}</div>;
}

function Rating({ e, onChange }: { e: Explanation; onChange: () => void }) {
  if (e.rating) return <p className="muted small">You rated this {e.rating.usefulness}/5.</p>;
  return (
    <p className="small">
      Useful?{" "}
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" className="chip" onClick={() => api.rate(e.id, n, null).then(onChange)}>{n}</button>
      ))}
    </p>
  );
}

export default function Explanations({ runId, hasAnalysis, items, onChange }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latest = items.find((e) => e.text);

  async function generate() {
    setBusy(true);
    setError(null);
    try {
      await api.explain(runId);
      onChange();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card stack-sm">
      <h2>Explanation</h2>
      {latest ? (
        <>
          <Checked e={latest} />
          <p className="muted small">
            {latest.model} · {latest.latency_ms} ms · ${latest.cost_usd ?? 0} ·{" "}
            {latest.number_check?.unmatched ?? 0} of {latest.number_check?.total ?? 0} numbers not found in the data
          </p>
          <Rating e={latest} onChange={onChange} />
        </>
      ) : (
        <p className="muted">Only the computed metrics are sent to the model, never raw sensor data.</p>
      )}
      <button type="button" onClick={generate} disabled={!hasAnalysis || busy}>
        {busy ? "Asking the model…" : latest ? "New explanation" : "Explain this run"}
      </button>
      {error && <p className="error small">{error}</p>}
    </div>
  );
}
