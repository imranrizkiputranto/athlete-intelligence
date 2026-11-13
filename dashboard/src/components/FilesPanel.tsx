import { useEffect, useState, type ChangeEvent } from "react";
import { api } from "../api";
import { fmtBytes, fmtDate } from "../format";
import type { Run, RunDetail } from "../types";

export default function FilesPanel({ detail, onChange }: { detail: RunDetail; onChange: () => void }) {
  const [otherRuns, setOtherRuns] = useState<Run[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    api.runs().then((rs) => setOtherRuns(rs.filter((r) => r.id !== detail.run.id))).catch(() => undefined);
  }, [detail.run.id]);

  async function move(fileId: string, target: string) {
    if (!target) return;
    await api.moveFile(fileId, target);
    setMsg("File moved; both runs are being reprocessed.");
    onChange();
  }

  async function uploadHr(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setMsg("Uploading…");
    try {
      await api.uploadHr(detail.run.id, file);
      setMsg(`${file.name} uploaded.`);
      onChange();
    } catch (err) {
      setMsg((err as Error).message);
    }
    e.target.value = "";
  }

  const moveSelect = (fileId: string) => (
    <select defaultValue="" onChange={(e) => move(fileId, e.target.value)}>
      <option value="">Move to…</option>
      <option value="new">A new run</option>
      {otherRuns.map((r) => (
        <option key={r.id} value={r.id}>{fmtDate(r.started_at ?? r.created_at)} ({r.pods.join("+") || "empty"})</option>
      ))}
    </select>
  );

  return (
    <details className="card">
      <summary><h2 className="inline">Files ({detail.pod_files.length + detail.hr_files.length})</h2></summary>
      <table className="files">
        <thead><tr><th>File</th><th>Pod</th><th>Size</th><th>CRC-32</th><th>Uploaded</th><th /></tr></thead>
        <tbody>
          {detail.pod_files.map((f) => (
            <tr key={f.id}>
              <td>{f.stored_name}</td><td>{f.pod_id}{f.foot ? ` (${f.foot})` : ""}</td><td>{fmtBytes(f.bytes)}</td>
              <td className="mono">{f.crc32}</td><td>{fmtDate(f.uploaded_at)}</td><td>{moveSelect(f.id)}</td>
            </tr>
          ))}
          {detail.hr_files.map((f) => (
            <tr key={f.id}>
              <td>{f.original_name}</td><td>heart rate</td><td>{fmtBytes(f.bytes)}</td><td />
              <td>{fmtDate(f.uploaded_at)}</td><td>{moveSelect(f.id)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small">
        Add heart rate (Sensor Logger export, .csv or .zip):{" "}
        <input type="file" accept=".csv,.zip" onChange={uploadHr} />
      </p>
      <p className="small">
        <button type="button" className="chip" onClick={() => api.reprocess(detail.run.id).then(onChange)}>Reprocess</button>
      </p>
      {msg && <p className="muted small">{msg}</p>}
    </details>
  );
}
