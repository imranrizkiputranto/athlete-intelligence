import { useEffect, useState, type ChangeEvent } from "react";
import { api } from "../api";
import { fmtBytes, fmtDate } from "../format";
import type { Run, RunDetail } from "../types";
import { Icon } from "./ui";

export default function FilesPanel({ detail, onChange }: { detail: RunDetail; onChange: () => void }) {
  const [otherRuns, setOtherRuns] = useState<Run[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    api.runs().then((rs) => setOtherRuns(rs.filter((r) => r.id !== detail.run.id))).catch(() => undefined);
  }, [detail.run.id]);

  async function move(fileId: string, target: string) {
    if (!target) return;
    await api.moveFile(fileId, target);
    setMsg("File moved. Both runs are being reprocessed.");
    onChange();
  }

  async function uploadHr(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setMsg("Uploading…");
    try {
      await api.uploadHr(detail.run.id, file);
      setMsg(`${file.name} uploaded. Reprocessing.`);
      onChange();
    } catch (err) {
      setMsg((err as Error).message);
    }
    e.target.value = "";
  }

  const moveSelect = (fileId: string) => (
    <select className="input" style={{ minHeight: 36, padding: "4px 8px", width: "auto" }} defaultValue=""
      aria-label="Move this file to another run" onChange={(e) => move(fileId, e.target.value)}>
      <option value="">Move to…</option>
      <option value="new">A new run</option>
      {otherRuns.map((r) => (
        <option key={r.id} value={r.id}>{fmtDate(r.started_at ?? r.created_at)} ({r.pods.join("+") || "empty"})</option>
      ))}
    </select>
  );

  return (
    <section className="stack-sm" aria-labelledby="files-title">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div className="stack-sm" style={{ gap: 4 }}>
          <span className="eyebrow mono">Data</span>
          <h2 id="files-title" className="card-title">Files in this run</h2>
        </div>
        <div className="row">
          <label className="btn btn--sm" style={{ cursor: "pointer" }}>
            <Icon.upload /> Add heart rate
            <input type="file" accept=".csv,.zip" onChange={uploadHr} className="sr-only" />
          </label>
          <button type="button" className="btn btn--sm" onClick={() => api.reprocess(detail.run.id).then(onChange)}>
            <Icon.refresh /> Reprocess
          </button>
        </div>
      </div>
      <div className="table-wrap">
        <table className="log">
          <caption className="sr-only">Files grouped into this run</caption>
          <thead><tr><th className="mono">File</th><th className="mono">Source</th><th className="mono num">Size</th><th className="mono">CRC-32</th><th className="mono">Uploaded</th><th /></tr></thead>
          <tbody>
            {detail.pod_files.map((f) => (
              <tr key={f.id}>
                <td className="mono">{f.stored_name}</td>
                <td className="mono">{f.pod_id}{f.foot ? ` · ${f.foot}` : ""}</td>
                <td className="mono num">{fmtBytes(f.bytes)}</td>
                <td className="mono">{f.crc32}</td>
                <td className="mono">{fmtDate(f.uploaded_at)}</td>
                <td>{moveSelect(f.id)}</td>
              </tr>
            ))}
            {detail.hr_files.map((f) => (
              <tr key={f.id}>
                <td className="mono">{f.original_name}</td>
                <td className="mono">heart rate</td>
                <td className="mono num">{fmtBytes(f.bytes)}</td>
                <td />
                <td className="mono">{fmtDate(f.uploaded_at)}</td>
                <td>{moveSelect(f.id)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mono subtle">Heart rate: Sensor Logger export (.csv or .zip). {msg}</p>
    </section>
  );
}
