import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, saveFile } from "../services/api";
import { useApp } from "../app/AppContext";
import { t } from "../i18n";

const SLOT_KEY = { morning: "morning", noon: "noon", night: "night", bedtime: "bedtime" } as const;
interface Row { date: string; slot: keyof typeof SLOT_KEY; items: { schedule_id: string; name: string; strength: string | null; doses: number; food_cue: string | null; status: string }[] }

function useProfileId() {
  const { profileId } = useApp();
  const q = useQuery({ queryKey: ["profiles"], queryFn: () => api<{ id: string }[]>("/profiles") });
  return profileId ?? q.data?.[0]?.id ?? null;
}

export function Schedule() {
  const { lang } = useApp();
  const pid = useProfileId();
  const qc = useQueryClient();
  const tt = useQuery({ queryKey: ["tt", pid], enabled: !!pid, queryFn: () => api<{ rows: Row[]; prn: { schedule_id: string; name: string; note: string }[] }>(`/profiles/${pid}/timetable?days=7`) });
  const rf = useQuery({ queryKey: ["rf", pid], enabled: !!pid, queryFn: () => api<{ name: string; status: string; estimated_days_left?: number; note?: string }[]>(`/profiles/${pid}/refill-radar`) });
  const log = useMutation({ mutationFn: (v: { sid: string; day: string; slot: string; status: string }) => api(`/schedules/${v.sid}/log`, { method: "POST", body: JSON.stringify({ day: v.day, slot: v.slot, status: v.status }) }), onSuccess: () => { qc.invalidateQueries({ queryKey: ["tt"] }); qc.invalidateQueries({ queryKey: ["rf"] }); } });
  const days = [...new Set(tt.data?.rows.map((r) => r.date))];
  return (
    <div className="flex flex-col gap-3">
      <h1 className="text-2xl font-bold">Medicine schedule</h1>
      <p className="text-sm text-[var(--muted)]">Only medicines you confirmed appear here. Times come from your prescription.</p>
      {tt.isLoading && <div className="card animate-pulse h-20" />}
      {tt.data && days.length === 0 && <div className="card">Nothing scheduled. Confirm a medicine on a prescription, then add it to the schedule.</div>}
      {days.map((d) => (
        <div key={d} className="card"><h2 className="font-semibold">{d}</h2>
          {tt.data?.rows.filter((r) => r.date === d).map((r) => (
            <div key={r.slot} className="mt-2"><div className="text-sm font-medium">{t(lang, SLOT_KEY[r.slot])}</div>
              {r.items.map((i) => (
                <div key={i.schedule_id} className="flex items-center justify-between gap-2 py-1">
                  <span>{i.name} {i.strength} × {i.doses}{i.food_cue ? ` · ${i.food_cue}` : ""}</span>
                  <div className="flex gap-1">
                    <button className={i.status === "taken" ? "btn" : "btn btn-ghost"} aria-pressed={i.status === "taken"} onClick={() => log.mutate({ sid: i.schedule_id, day: d, slot: r.slot, status: i.status === "taken" ? "pending" : "taken" })}>{i.status === "taken" ? "Taken" : "Mark taken"}</button>
                    <button className={i.status === "skipped" ? "btn" : "btn btn-ghost"} onClick={() => log.mutate({ sid: i.schedule_id, day: d, slot: r.slot, status: i.status === "skipped" ? "pending" : "skipped" })}>Skip</button>
                  </div>
                </div>))}
            </div>))}
        </div>))}
      {tt.data && tt.data.prn.length > 0 && <div className="card"><h2 className="font-semibold">Only if needed</h2>{tt.data.prn.map((p) => <div key={p.schedule_id}>{p.name}<div className="text-xs text-[var(--muted)]">{p.note}</div></div>)}</div>}
      {rf.data && rf.data.length > 0 && <div className="card"><h2 className="font-semibold">Refill radar</h2>{rf.data.map((r) => <div key={r.name} className="flex justify-between gap-2"><span>{r.name}</span><span>{r.status === "unavailable" ? "supply not entered" : `${r.status}: about ${r.estimated_days_left} days (estimate)`}</span></div>)}</div>}
    </div>
  );
}

export function Cabinet() {
  const pid = useProfileId();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["cab", pid], enabled: !!pid, queryFn: () => api<{ id: string; name: string; expiry_date: string | null; status: string; days_left?: number }[]>(`/profiles/${pid}/cabinet`) });
  const [name, setName] = useState(""); const [exp, setExp] = useState("");
  const add = useMutation({ mutationFn: () => api(`/profiles/${pid}/cabinet`, { method: "POST", body: JSON.stringify({ name, expiry_date: exp || null }) }), onSuccess: () => { setName(""); setExp(""); qc.invalidateQueries({ queryKey: ["cab"] }); } });
  const del = useMutation({ mutationFn: (id: string) => api(`/profiles/${pid}/cabinet/${id}`, { method: "DELETE" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["cab"] }) });
  const submit = (e: FormEvent) => { e.preventDefault(); add.mutate(); };
  return (
    <div className="flex flex-col gap-3">
      <h1 className="text-2xl font-bold">Medicine cabinet</h1>
      <form onSubmit={submit} className="card flex flex-col gap-2">
        <input className="field" placeholder="Medicine name" value={name} onChange={(e) => setName(e.target.value)} required />
        <label>Expiry date (from the pack)<input className="field" type="date" value={exp} onChange={(e) => setExp(e.target.value)} /></label>
        {add.isError && <p role="alert" className="text-red-600">{(add.error as Error).message}</p>}
        <button className="btn">Add</button>
      </form>
      {q.data?.length === 0 && <div className="card">No medicines added yet.</div>}
      {q.data?.map((c) => (
        <div key={c.id} className="card flex justify-between items-center gap-2">
          <div><strong>{c.name}</strong><div className={`text-sm ${c.status === "expired" ? "text-red-600" : c.status === "expiring_soon" ? "text-amber-700" : "text-[var(--muted)]"}`}>{c.status === "unknown" ? "No expiry entered" : `${c.status.replaceAll("_", " ")} (${c.expiry_date})`}</div></div>
          <button className="btn btn-ghost" onClick={() => del.mutate(c.id)}>Remove</button>
        </div>))}
    </div>
  );
}

const KINDS: [string, string][] = [["lab", "Simplified lab report"], ["timetable", "Medication timetable"], ["visit_brief", "Doctor / pharmacist visit brief"], ["history", "Document history"], ["emergency_card", "Emergency card"]];

export function Exports() {
  const pid = useProfileId();
  const qc = useQueryClient();
  const em = useQuery({ queryKey: ["em", pid], enabled: !!pid, queryFn: () => api<{ id: string; kind: string; text: string }[]>(`/profiles/${pid}/emergency`) });
  const [kind, setKind] = useState("allergy"); const [text, setText] = useState("");
  const [dlErr, setDlErr] = useState("");
  const add = useMutation({ mutationFn: () => api(`/profiles/${pid}/emergency`, { method: "POST", body: JSON.stringify({ kind, text }) }), onSuccess: () => { setText(""); qc.invalidateQueries({ queryKey: ["em"] }); } });
  return (
    <div className="flex flex-col gap-3">
      <h1 className="text-2xl font-bold">Reports &amp; Emergency card</h1>
      <p className="text-sm text-[var(--muted)]">Exports include only values you confirmed, with the standard disclaimer.</p>
      {dlErr && <p role="alert" className="text-red-600">{dlErr}</p>}
      {KINDS.map(([k, label]) => (
        <div key={k} className="card flex items-center justify-between gap-2 flex-wrap"><span>{label}</span>
          <span className="flex gap-2">{["pdf", "csv", "json"].map((f) => <button key={f} className="btn btn-ghost flex items-center" aria-label={`${label} ${f.toUpperCase()}`} onClick={() => { setDlErr(""); saveFile(`/profiles/${pid}/exports/${k}?fmt=${f}`, `medplain_${k}.${f}`).catch((e: unknown) => setDlErr(e instanceof Error ? e.message : String(e))); }}>{f.toUpperCase()}</button>)}</span></div>))}
      <div className="card flex flex-col gap-2"><h2 className="font-semibold">Emergency card entries</h2>
        {em.data?.map((e) => <div key={e.id}>{e.kind}: {e.text}</div>)}
        <select className="field" value={kind} onChange={(e) => setKind(e.target.value)}><option value="allergy">Allergy</option><option value="contact">Emergency contact</option></select>
        <input className="field" value={text} onChange={(e) => setText(e.target.value)} placeholder="Enter exactly as you know it" />
        <button className="btn" disabled={!text} onClick={() => add.mutate()}>Add entry</button></div>
    </div>
  );
}
