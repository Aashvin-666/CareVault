import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../services/api";
import { useApp } from "../app/AppContext";
import { useProfileId } from "../hooks/useProfileId";

interface Obs { id: string; raw_name: string; analyte: string | null; value: number; comparator: string | null; unit: string | null; reference_interval: string; original_flag: string | null; problems: string[]; verification_status: string; glossary: { term: string; description: string; reviewed: boolean } | null }
interface Item { id: string; raw_text: string; name: string | null; strength: string | null; frequency_code: string | null; slots: string[]; is_prn: boolean; duration_days: number | null; food_cue: string | null; ambiguities: string[]; verification_status: string; catalog_id: number | null }
interface Cand { id: number; brand: string; strength: string; source: string; jurisdiction: string; match_type: string; score: number }

export function Lab() {
  const { docId = "" } = useParams();
  const { lang } = useApp();
  const profileId = useProfileId();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["lab", docId, lang], queryFn: () => api<{ observations: Obs[] }>(`/documents/${docId}/lab?lang=${lang}`), retry: false });
  const parse = useMutation({ mutationFn: () => api(`/documents/${docId}/lab/parse`, { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["lab"] }) });
  const act = useMutation({ mutationFn: (v: { id: string; action: string }) => api(`/lab/observations/${v.id}/review`, { method: "POST", body: JSON.stringify({ action: v.action }) }), onSuccess: () => qc.invalidateQueries({ queryKey: ["lab"] }) });
  const [analyte, setAnalyte] = useState("");
  const trend = useQuery({ queryKey: ["trend", profileId, analyte], enabled: !!analyte && !!profileId, queryFn: () => api<{ comparable: boolean; reason: string | null; unit?: string; points: { date: string; value: number }[]; note?: string }>(`/profiles/${profileId}/lab/trend?analyte=${encodeURIComponent(analyte)}`) });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-2 items-center justify-between"><h1 className="text-xl font-bold">Lab results</h1><Link className="btn btn-ghost flex items-center" to={`/review/${docId}`}>Original</Link></div>
      <p className="text-sm text-[var(--muted)]">Values are shown as printed in your report. Reference intervals come from the report itself. This is not a diagnosis.</p>
      <button className="btn w-fit" onClick={() => parse.mutate()} disabled={parse.isPending}>Read lab values from this document</button>
      {parse.isError && <p role="alert" className="text-red-600">{(parse.error as Error).message}</p>}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm min-w-[560px]">
          <thead><tr><th>Test</th><th>Result</th><th>Report range</th><th>Flag</th><th>Status</th><th /></tr></thead>
          <tbody>{q.data?.observations.map((o) => (
            <tr key={o.id} className="border-t border-[var(--line)] align-top">
              <td className="py-2"><div>{o.glossary?.term ?? o.raw_name}</div>{o.glossary && <div className="text-xs text-[var(--muted)]">{o.glossary.description}{!o.glossary.reviewed && " (draft wording)"}</div>}{o.problems.length > 0 && <div className="text-xs text-amber-700">{o.problems.join(", ").replaceAll("_", " ")}</div>}</td>
              <td>{o.comparator}{o.value} {o.unit}</td><td>{o.reference_interval}</td><td>{o.original_flag ?? "-"}</td><td>{o.verification_status.replaceAll("_", " ")}</td>
              <td className="flex gap-1 py-1"><button className="btn" onClick={() => act.mutate({ id: o.id, action: "accept" })}>Accept</button><button className="btn btn-ghost" onClick={() => act.mutate({ id: o.id, action: "reject" })}>Reject</button></td>
            </tr>))}</tbody>
        </table>
      </div>
      {act.isError && <p role="alert" className="text-red-600">{(act.error as Error).message}</p>}
      <div className="card flex flex-col gap-2">
        <h2 className="font-semibold">Trend (confirmed values only)</h2>
        <select className="field max-w-xs" aria-label="Test" value={analyte} onChange={(e) => setAnalyte(e.target.value)}>
          <option value="">Choose a test</option>{[...new Set(q.data?.observations.map((o) => o.analyte).filter(Boolean))].map((a) => <option key={a}>{a}</option>)}
        </select>
        {trend.data && !trend.data.comparable && <p>Not enough comparable confirmed values ({trend.data.reason?.replaceAll("_", " ")}).</p>}
        {trend.data?.comparable && (<div style={{ height: 240 }}><ResponsiveContainer><LineChart data={trend.data.points}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="date" /><YAxis unit={` ${trend.data.unit}`} width={90} /><Tooltip /><Line dataKey="value" stroke="#0f766e" /></LineChart></ResponsiveContainer><p className="text-xs">{trend.data.note}</p></div>)}
      </div>
    </div>
  );
}

export function Rx() {
  const { docId = "" } = useParams();
  const profileId = useProfileId();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["rx", docId], queryFn: () => api<{ items: Item[] }>(`/documents/${docId}/prescription`), retry: false });
  const refresh = () => qc.invalidateQueries({ queryKey: ["rx"] });
  const parse = useMutation({ mutationFn: () => api(`/documents/${docId}/prescription/parse`, { method: "POST" }), onSuccess: refresh });
  const act = useMutation({ mutationFn: (v: { id: string; body: object }) => api(`/prescription-items/${v.id}/review`, { method: "POST", body: JSON.stringify(v.body) }), onSuccess: refresh });
  const [open, setOpen] = useState<string | null>(null);
  const [freq, setFreq] = useState("");
  const cands = useQuery({ queryKey: ["cands", open], enabled: !!open, queryFn: () => api<{ candidates: Cand[] }>(`/prescription-items/${open}/candidates`) });
  const dups = useQuery({ queryKey: ["dups", profileId, q.dataUpdatedAt], enabled: !!profileId, queryFn: () => api<{ overlaps: { ingredient: string; items: { name: string }[] }[]; message: string }>(`/profiles/${profileId}/prescriptions/duplicates`) });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex justify-between items-center"><h1 className="text-xl font-bold">Prescription</h1><Link className="btn btn-ghost flex items-center" to={`/review/${docId}`}>Original</Link></div>
      <p className="text-sm text-[var(--muted)]">Shorthand below is a possible reading of what is printed. Confirm each one against the original. Nothing is scheduled until you confirm it.</p>
      <button className="btn w-fit" onClick={() => parse.mutate()}>Read medicines from this document</button>
      {act.isError && <p role="alert" className="text-red-600">{(act.error as Error).message}</p>}
      {q.data?.items.map((i) => (
        <div key={i.id} className="card flex flex-col gap-1">
          <strong>{i.name} {i.strength}</strong>
          <div className="text-sm">{i.is_prn ? "Only if needed (kept separate from fixed doses)" : i.frequency_code ? `Possible reading: ${i.frequency_code}${i.slots.length ? ` (${i.slots.join(", ")})` : ""}` : "Frequency not found"}{i.duration_days ? ` · ${i.duration_days} days` : ""}{i.food_cue ? ` · ${i.food_cue}` : ""}</div>
          <div className="text-xs text-[var(--muted)]">Printed: {i.raw_text} · {i.verification_status.replaceAll("_", " ")}</div>
          {i.ambiguities.length > 0 && <div className="text-xs text-amber-700">Needs your check: {i.ambiguities.join(", ").replaceAll("_", " ")}</div>}
          <div className="flex gap-2 flex-wrap">
            <button className="btn" onClick={() => act.mutate({ id: i.id, body: { action: "accept" } })}>Confirm</button>
            <button className="btn btn-ghost" onClick={() => setOpen(open === i.id ? null : i.id)}>Match medicine</button>
            <button className="btn btn-ghost" onClick={() => act.mutate({ id: i.id, body: { action: "reject" } })}>Reject</button>
          </div>
          {i.ambiguities.includes("frequency_missing") && <div className="flex gap-2"><input className="field" placeholder="Frequency from original, e.g. 1-0-1" value={freq} onChange={(e) => setFreq(e.target.value)} /><button className="btn" disabled={!freq} onClick={() => act.mutate({ id: i.id, body: { action: "correct", frequency_code: freq } })}>Save</button></div>}
          {open === i.id && cands.data?.candidates.map((c) => (
            <div key={c.id} className="flex justify-between gap-2 border-t border-[var(--line)] pt-1 text-sm"><span>{c.brand} {c.strength} · {c.jurisdiction} · possible match</span><button className="btn btn-ghost" onClick={() => act.mutate({ id: i.id, body: { action: "uncertain", catalog_id: c.id } })}>Use</button></div>))}
          {open === i.id && cands.data?.candidates.length === 0 && <div className="text-sm">No candidates in the local catalogue.</div>}
        </div>))}
      {dups.data && dups.data.overlaps.length > 0 && (
        <div role="alert" className="card border-amber-400"><strong>Shared active ingredient</strong>
          {dups.data.overlaps.map((o) => <div key={o.ingredient}>{o.ingredient}: {o.items.map((x) => x.name).join(", ")}</div>)}
          <p className="text-sm">{dups.data.message}</p></div>)}
    </div>
  );
}
