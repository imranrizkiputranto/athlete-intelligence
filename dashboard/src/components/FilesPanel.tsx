import { useEffect, useState, type ChangeEvent } from "react";
import { READ_ONLY } from "../config";
import { api } from "../api";
import { fmtBytes, fmtDate } from "../format";
import type { HrFile, PhoneRole, Run, RunDetail } from "../types";
import { Icon } from "./ui";

export const ROLE_LABEL: Record<PhoneRole, string> = { left: "Left foot", right: "Right foot", hr: "HR phone" };
const ROLE_HINT: Record<PhoneRole, string> = {
  left: "iPhone in the left armband",
  right: "iPhone in the right armband",
  hr: "Thigh-pocket phone with the heart-rate strap",
};
const ROLES: PhoneRole[] = ["left", "right", "hr"];
const roleOf = (f: HrFile): PhoneRole => f.role ?? "hr";

/** Manual fallback for a three-phone run: one Sensor Logger export zip per phone. */
function Slot({ role, file, busy, onPick, onMount }: {
  role: PhoneRole; file?: HrFile; busy: boolean; onPick: (role: PhoneRole, e: ChangeEvent<HTMLInputElement>) => void;
  onMount: (file: HrFile, mount: "foot" | "shin") => void;
}) {
  return (
    <div className={`card slot${file ? " slot--filled" : ""}`}>
      <div className="row between" style={{ alignItems: "start" }}>
        <div className="stack-sm" style={{ gap: 2 }}>
          <span className="label"><b>{ROLE_LABEL[role]}</b></span>
          <span className="small muted">{ROLE_HINT[role]}</span>
        </div>
        {file ? <span className="badge badge--live">Added</span> : <span className="badge badge--soon">Empty</span>}
      </div>
      {file ? (
        <p className="mono small" style={{ margin: 0, overflowWrap: "anywhere" }}>
          {file.original_name}<br /><span className="muted">{fmtBytes(file.bytes)} · {fmtDate(file.uploaded_at)}</span>
        </p>
      ) : (
        <p className="small muted" style={{ margin: 0 }}>No export yet.</p>
      )}
      {file && role !== "hr" && (
        <label className="row small" style={{ gap: 8 }}>
          <span className="muted">Worn on the</span>
          <select className="input" style={{ minHeight: 32, padding: "2px 8px", width: "auto" }} value={file.mount ?? "foot"}
            disabled={busy} onChange={(e) => onMount(file, e.target.value as "foot" | "shin")}
            aria-label={`${ROLE_LABEL[role]}: where the phone was worn`}>
            <option value="foot">foot (contact time computed)</option>
            <option value="shin">shin (no contact time)</option>
          </select>
        </label>
      )}
      <label className={`btn btn--sm${busy ? " is-disabled" : ""}`} style={{ cursor: busy ? "wait" : "pointer", justifySelf: "start" }}>
        <Icon.upload /> {file ? "Replace" : "Add export"}
        <input type="file" accept={role === "hr" ? ".zip,.csv" : ".zip"} disabled={busy}
          onChange={(e) => onPick(role, e)} className="sr-only" aria-label={`${ROLE_LABEL[role]}: Sensor Logger export zip`} />
      </label>
    </div>
  );
}

export default function FilesPanel({ detail, onChange }: { detail: RunDetail; onChange: () => void }) {
  const [otherRuns, setOtherRuns] = useState<Run[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.runs().then((rs) => setOtherRuns(rs.filter((r) => r.id !== detail.run.id))).catch(() => undefined);
  }, [detail.run.id]);

  async function move(fileId: string, target: string) {
    if (!target) return;
    await api.moveFile(fileId, target);
    setMsg("File moved. Both runs are being reprocessed.");
    onChange();
  }

  async function upload(role: PhoneRole, e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    setMsg(`Uploading ${file.name} as ${ROLE_LABEL[role].toLowerCase()}…`);
    try {
      const r = await api.uploadPhone(detail.run.id, role, file);
      setMsg(`${file.name} added as ${ROLE_LABEL[role].toLowerCase()}${r.replaced.length ? " (replaced the earlier file)" : ""}. The run is being reprocessed.`);
      onChange();
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function setMount(file: HrFile, mount: "foot" | "shin") {
    setBusy(true);
    try {
      await api.setMount(file.id, mount);
      setMsg(`Marked as worn on the ${mount}. The run is being reprocessed.`);
      onChange();
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const bySlot = new Map(detail.hr_files.map((f) => [roleOf(f), f]));
  const moveSelect = (fileId: string) => (
    <select className="input" style={{ minHeight: 36, padding: "4px 8px", width: "auto" }} defaultValue=""
      aria-label="Move this file to another run" onChange={(e) => move(fileId, e.target.value)}>
      <option value="">Move to…</option>
      <option value="new">A new run</option>
      {otherRuns.map((r) => (
        <option key={r.id} value={r.id}>{fmtDate(r.started_at ?? r.created_at)} ({r.pods.join("+") || "phones"})</option>
      ))}
    </select>
  );

  return (
    <section className="stack-sm" aria-labelledby="files-title">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div className="stack-sm" style={{ gap: 4 }}>
          <span className="label"><b>Data</b> · raw files</span>
          <h2 id="files-title" className="display" style={{ fontSize: 44 }}>Files<span className="dim">in this run</span></h2>
        </div>
        {!READ_ONLY && (
          <button type="button" className="btn btn--sm" onClick={() => api.reprocess(detail.run.id).then(onChange)}>
            <Icon.refresh /> Reprocess
          </button>
        )}
      </div>

      {!READ_ONLY && (
        <>
          <p className="small muted" style={{ margin: 0 }}>
            Manual upload, for when a stream fails or for older runs: one Sensor Logger export zip per phone.
            Foot phones give contact time and asymmetry; the HR phone gives heart rate. The run is re-analysed after each upload.
          </p>
          <div className="slots">
            {ROLES.map((role) => <Slot key={role} role={role} file={bySlot.get(role)} busy={busy} onPick={upload} onMount={setMount} />)}
          </div>
          {msg && <p className="label" role="status">{msg}</p>}
        </>
      )}

      {(detail.pod_files.length > 0 || detail.hr_files.length > 0) && (
        <div className="table-wrap">
          <table className="log">
            <caption className="sr-only">Files grouped into this run</caption>
            <thead><tr><th>File</th><th>Source</th><th className="r">Size</th><th>CRC-32</th><th>Uploaded</th>{!READ_ONLY && <th />}</tr></thead>
            <tbody>
              {detail.pod_files.map((f) => (
                <tr key={f.id}>
                  <td className="mono">{f.stored_name}</td>
                  <td className="mono">{f.pod_id}{f.foot ? ` · ${f.foot}` : ""}</td>
                  <td className="mono r">{fmtBytes(f.bytes)}</td>
                  <td className="mono">{f.crc32}</td>
                  <td className="mono">{fmtDate(f.uploaded_at)}</td>
                  {!READ_ONLY && <td>{moveSelect(f.id)}</td>}
                </tr>
              ))}
              {detail.hr_files.map((f) => (
                <tr key={f.id}>
                  <td className="mono">{f.original_name}</td>
                  <td>{ROLE_LABEL[roleOf(f)]}</td>
                  <td className="mono r">{fmtBytes(f.bytes)}</td>
                  <td className="mono">{f.crc32 ?? ""}</td>
                  <td className="mono">{fmtDate(f.uploaded_at)}</td>
                  {!READ_ONLY && <td>{moveSelect(f.id)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
