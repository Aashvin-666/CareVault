import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type DocDetail, type Field } from "../services/api";
import { useApp } from "../app/AppContext";

const ACTIONS: [string, string][] = [["accept", "Accept"], ["correct", "Correct"], ["reject", "Reject"], ["uncertain", "Mark uncertain"], ["require_review", "Require review"]];
const COLOR: Record<string, string> = { extracted_unreviewed: "#f59e0b", user_confirmed: "#0f766e", corrected_by_user: "#0ea5e9", rejected: "#94a3b8", requires_review: "#f59e0b", unavailable: "#94a3b8" };

export default function Review() {
  const { docId = "" } = useParams();
  const { mode } = useApp();
  const qc = useQueryClient();
  const [sel, setSel] = useState<string | null>(null);
  const [corr, setCorr] = useState("");
  const [page, setPage] = useState(1);
  const doc = useQuery({ queryKey: ["doc", docId], queryFn: () => api<DocDetail>(`/documents/${docId}`) });
  const fields = useQuery({ queryKey: ["fields", docId], queryFn: () => api<Field[]>(`/documents/${docId}/fields`) });
  const act = useMutation({
    mutationFn: (v: { id: string; action: string; corrected_value?: string }) =>
      api(`/fields/${v.id}/review`, { method: "POST", body: JSON.stringify({ action: v.action, corrected_value: v.corrected_value }) }),
    onSuccess: () => { setCorr(""); qc.invalidateQueries({ queryKey: ["fields", docId] }); },
  });
  const list = (fields.data ?? []).filter((f) => f.page === page);
  const cur = list.find((f) => f.id === sel);
  const showBoxes = true;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h1 className="text-xl font-bold truncate">{doc.data?.title ?? "Review"}</h1>
        <div className="flex gap-2"><Link className="btn btn-ghost flex items-center" to={`/lab/${docId}`}>Lab view</Link><Link className="btn btn-ghost flex items-center" to={`/rx/${docId}`}>Prescription view</Link><Link className="btn btn-ghost flex items-center" to={`/packaging/${docId}`}>Packaging</Link><Link className="btn btn-ghost flex items-center" to={`/bill/${docId}`}>Bill</Link><Link className="btn btn-ghost flex items-center" to="/library">Back</Link></div>
      </div>
      <p className="text-sm text-[var(--muted)]">Nothing here is confirmed until you accept or correct it. Check every value against the original image.</p>
      {fields.isLoading && <div className="card animate-pulse h-24" />}
      {doc.data?.status === "ocr_failed" && <div role="alert" className="card border-amber-400">Text reading did not complete. Your original file is safe. Retry from the Documents list once Tesseract is installed.</div>}
      <div className="grid gap-3 md:grid-cols-2">
        <div className="card relative overflow-auto">
          {(doc.data?.pages.length ?? 0) > 1 && (
            <select className="field mb-2" value={page} onChange={(e) => { setPage(Number(e.target.value)); setSel(null); }} aria-label="Page">
              {doc.data?.pages.map((p) => <option key={p.page} value={p.page}>Page {p.page}</option>)}
            </select>
          )}
          <div className="relative w-full">
            <img src={`/api/v1/documents/${docId}/pages/${page}/image`} alt="Original document" className="w-full block" />
            {showBoxes && list.map((f) => (
              <button key={f.id} aria-label={`Field: ${f.raw_text}`} onClick={() => setSel(f.id)}
                style={{ position: "absolute", left: `${f.bbox[0] * 100}%`, top: `${f.bbox[1] * 100}%`, width: `${f.bbox[2] * 100}%`, height: `${f.bbox[3] * 100}%`,
                  outline: `${f.id === sel ? 3 : 1}px solid ${COLOR[f.verification_status]}`, background: f.id === sel ? "rgba(45,212,191,.25)" : "transparent" }} />
            ))}
          </div>
        </div>
        <div className="flex flex-col gap-2">
          {list.length === 0 && !fields.isLoading && <div className="card">No text fields found on this page.</div>}
          {list.map((f) => (
            <div key={f.id} className={`card ${f.id === sel ? "ring-2 ring-teal-500" : ""}`}>
              <button className="text-left w-full min-h-11" onClick={() => setSel(f.id)}>
                <div className="font-medium">{f.user_correction ?? f.raw_text}</div>
                <div className="text-xs text-[var(--muted)]">{f.verification_status.replaceAll("_", " ")}{mode === "reviewer" && ` · ${f.engine} · conf ${f.confidence ?? "n/a"} · p${f.page} · ${f.bbox.map((n) => n.toFixed(3)).join(",")}`}</div>
              </button>
              {f.id === sel && (
                <div className="mt-2 flex flex-col gap-2">
                  {f.user_correction && <div className="text-xs">Original text: {f.raw_text}</div>}
                  <input className="field" placeholder="Corrected value" value={corr} onChange={(e) => setCorr(e.target.value)} aria-label="Corrected value" />
                  <div className="flex flex-wrap gap-2">
                    {ACTIONS.map(([a, label]) => (
                      <button key={a} className={a === "accept" ? "btn" : "btn btn-ghost"} disabled={act.isPending || (a === "correct" && !corr.trim())}
                        onClick={() => act.mutate({ id: f.id, action: a, corrected_value: a === "correct" ? corr : undefined })}>{label}</button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))}
          {cur === undefined && list.length > 0 && <p className="text-sm text-[var(--muted)]">Tap a box on the image or a row to review it.</p>}
        </div>
      </div>
    </div>
  );
}
