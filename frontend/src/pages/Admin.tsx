import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api";

interface DS { dataset_id: string; kind: string; licence_state: string; zone: string; file: string; source_rows: number; imported_rows: number; latest_import_status: string; quarantine_reason: string }
interface Med { id: number; brand: string; generic: string; strength: string; form: string; source: string; jurisdiction: string; verification_date: string; match_type: string }
const STATES = ["LICENSE_UNVERIFIED", "PENDING_REVIEW", "PROHIBITED"];
const PAGE = 20;

export default function Admin() {
  const qc = useQueryClient();
  const ds = useQuery({ queryKey: ["datasets"], queryFn: () => api<{ archive_found: boolean; catalogue_rows: number; zone_counts: Record<string, number>; datasets: DS[] }>("/datasets") });
  const imp = useMutation({ mutationFn: () => api("/datasets/import", { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["datasets"] }) });
  const lic = useMutation({ mutationFn: (v: { id: string; s: string }) => api(`/datasets/${encodeURIComponent(v.id)}/licence`, { method: "PATCH", body: JSON.stringify({ licence_state: v.s }) }), onSuccess: () => qc.invalidateQueries({ queryKey: ["datasets"] }) });
  const [q, setQ] = useState(""); const [off, setOff] = useState(0);
  const res = useQuery({ queryKey: ["med", q, off], enabled: q.length > 1, queryFn: () => api<{ items: Med[]; total: number }>(`/medicines/search?q=${encodeURIComponent(q)}&limit=${PAGE}&offset=${off}`) });
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">Datasets &amp; Diagnostics</h1>
      <div className="card flex flex-col gap-2">
        <div>Archive: <strong>{ds.data?.archive_found ? "found" : "not found"}</strong> · Catalogue rows: {ds.data?.catalogue_rows ?? 0} · Quarantined files: {ds.data?.zone_counts.quarantined ?? 0}</div>
        <button className="btn" disabled={imp.isPending} onClick={() => imp.mutate()}>Scan and import archive</button>
        <p className="text-sm text-[var(--muted)]">Verified licence approvals must be entered in a reviewed licence audit manifest and re-imported.</p>
        {imp.isError && <p role="alert" className="text-red-600">{(imp.error as Error).message}</p>}
      </div>
      {ds.data?.datasets.map((d) => (
        <div key={d.dataset_id} className="card flex flex-col gap-1">
          <strong className="break-all">{d.file}</strong>
          <span className="text-sm text-[var(--muted)]">{d.kind} · zone: {d.zone}</span>
          <span className="text-xs text-[var(--muted)]">Source rows: {d.source_rows} · Imported rows: {d.imported_rows} · {d.latest_import_status || "not imported"}</span>
          {d.quarantine_reason && <span className="text-amber-700 text-sm">{d.quarantine_reason}</span>}
          <select className="field" aria-label="Licence state" value={d.licence_state} onChange={(e) => lic.mutate({ id: d.dataset_id, s: e.target.value })}>
            {!STATES.includes(d.licence_state) && <option disabled>{d.licence_state}</option>}
            {STATES.map((s) => <option key={s}>{s}</option>)}
          </select>
          {d.kind === "nppa" && <span className="text-amber-700 text-sm">Quarantined: not an official price source.</span>}
        </div>
      ))}
      {lic.isError && <p role="alert" className="text-red-600">{(lic.error as Error).message}</p>}
      <div className="card flex flex-col gap-2">
        <h2 className="font-semibold">Medicine catalogue search</h2>
        <input className="field" placeholder="Brand or ingredient" value={q} onChange={(e) => { setQ(e.target.value); setOff(0); }} />
        {res.data?.items.map((m) => (
          <div key={m.id} className="border-t border-[var(--line)] pt-2">
            <strong>{m.brand}</strong> {m.strength} {m.form} <span className="text-xs">({m.match_type === "exact" ? "exact match" : "possible match, verify"})</span>
            <div className="text-xs text-[var(--muted)]">{m.generic} · {m.jurisdiction} · {m.verification_date}</div>
          </div>
        ))}
        {res.data && <div className="flex gap-2 items-center">
          <button className="btn btn-ghost" disabled={off === 0} onClick={() => setOff(off - PAGE)}>Prev</button>
          <span className="text-sm">{res.data.total} results</span>
          <button className="btn btn-ghost" disabled={off + PAGE >= res.data.total} onClick={() => setOff(off + PAGE)}>Next</button></div>}
      </div>
    </div>
  );
}
