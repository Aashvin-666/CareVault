import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { QRCodeSVG } from "qrcode.react";
import { api } from "../services/api";
import { useApp } from "../app/AppContext";
import { useProfileId } from "../hooks/useProfileId";

interface PF { raw: string | null; value: string | null; status: string }
const KEYS = ["product", "strength", "batch", "mfg", "expiry", "mrp", "manufacturer"];

export function Packaging() {
  const { docId = "" } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["pack", docId], queryFn: () => api<{ id: string; fields: Record<string, PF>; qr: { available: boolean; codes: { text: string }[]; diffs?: { raw_payload: string; comparison: Record<string, string>; note: string }[]; reason?: string } }>(`/documents/${docId}/packaging`), retry: false });
  const parse = useMutation({ mutationFn: () => api(`/documents/${docId}/packaging/parse`, { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["pack"] }) });
  const rev = useMutation({ mutationFn: (v: { k: string; action: string }) => api(`/packaging/${q.data!.id}/fields/${v.k}/review`, { method: "POST", body: JSON.stringify({ action: v.action }) }), onSuccess: () => qc.invalidateQueries({ queryKey: ["pack"] }) });
  const nsq = useMutation({ mutationFn: () => api<{ status: string; message: string; based_on_unreviewed_fields: boolean }>(`/packaging/${q.data!.id}/nsq-check`, { method: "POST" }) });
  const cab = useMutation({ mutationFn: () => api(`/packaging/${q.data!.id}/add-to-cabinet`, { method: "POST" }) });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex justify-between"><h1 className="text-xl font-bold">Medicine packaging</h1><Link className="btn btn-ghost flex items-center" to={`/review/${docId}`}>Original</Link></div>
      <button className="btn w-fit" onClick={() => parse.mutate()}>Read packaging text</button>
      {q.data && KEYS.map((k) => { const f = q.data.fields[k]; return (
        <div key={k} className="card flex items-center justify-between gap-2 flex-wrap"><div><div className="text-xs uppercase text-[var(--muted)]">{k}</div><div>{f.value ?? "Unavailable"}</div><div className="text-xs text-[var(--muted)]">{f.status.replaceAll("_", " ")}</div></div>
          {f.value && <button className="btn" onClick={() => rev.mutate({ k, action: "accept" })}>Confirm</button>}</div>); })}
      {rev.isError && <p role="alert" className="text-red-600">{(rev.error as Error).message}</p>}
      {q.data && <div className="card"><h2 className="font-semibold">QR / barcode</h2>
        {!q.data.qr.available && <p>Decoder not installed (optional): {q.data.qr.reason}</p>}
        {q.data.qr.available && q.data.qr.codes.length === 0 && <p>No code found. That alone says nothing about whether a medicine is genuine.</p>}
        {q.data.qr.diffs?.map((d, i) => <div key={i} className="text-sm break-all">Raw: {d.raw_payload}<br />Batch: {d.comparison.batch} · Expiry: {d.comparison.expiry}<p className="text-xs">{d.note}</p></div>)}</div>}
      {q.data && <div className="flex gap-2 flex-wrap"><button className="btn btn-ghost" onClick={() => nsq.mutate()}>Check imported safety notices</button><button className="btn btn-ghost" onClick={() => cab.mutate()}>Add to cabinet</button></div>}
      {nsq.data && <div role="status" className="card">{nsq.data.status.replaceAll("_", " ")}: {nsq.data.message}{nsq.data.based_on_unreviewed_fields && " (uses fields you have not confirmed yet)"}</div>}
      {cab.isError && <p role="alert" className="text-red-600">{(cab.error as Error).message}</p>}
      {cab.isSuccess && <p role="status">Added to cabinet.</p>}
    </div>
  );
}

interface Bill { id: string; bill_no: string | null; bill_date: string | null; printed_total: string | null; recalculated_total: string; flags: string[]; verification_status: string; items: { id: string; name: string; qty: number; unit_price: string | null; amount: string | null; flags: string[] }[]; note: string }
export function BillPage() {
  const { docId = "" } = useParams();
  const profileId = useProfileId();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["bill", docId], queryFn: () => api<Bill>(`/documents/${docId}/bill`), retry: false });
  const parse = useMutation({ mutationFn: () => api(`/documents/${docId}/bill/parse`, { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["bill"] }) });
  const acc = useMutation({ mutationFn: () => api(`/bills/${q.data!.id}/review`, { method: "POST", body: JSON.stringify({ action: "accept" }) }), onSuccess: () => qc.invalidateQueries({ queryKey: ["bill"] }) });
  const sum = useQuery({ queryKey: ["bsum", profileId, q.dataUpdatedAt], enabled: !!profileId, queryFn: () => api<{ months: Record<string, string>; bills_counted: number }>(`/profiles/${profileId}/bills/summary`) });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex justify-between"><h1 className="text-xl font-bold">Pharmacy bill</h1><Link className="btn btn-ghost flex items-center" to={`/review/${docId}`}>Original</Link></div>
      <button className="btn w-fit" onClick={() => parse.mutate()}>Read bill lines</button>
      {q.data && <>
        <div className="card">Bill {q.data.bill_no ?? "no. unavailable"} · {q.data.bill_date ?? "date unavailable"}<br />Printed total: {q.data.printed_total ?? "not found"} · Recalculated from lines: {q.data.recalculated_total}</div>
        <div className="overflow-x-auto"><table className="w-full text-sm min-w-[480px]"><thead><tr className="text-left"><th>Item</th><th>Qty</th><th>Rate</th><th>Amount</th></tr></thead><tbody>
          {q.data.items.map((i) => <tr key={i.id} className="border-t border-[var(--line)]"><td>{i.name}{i.flags.length > 0 && <div className="text-xs text-amber-700">{i.flags.join("; ")}</div>}</td><td>{i.qty}</td><td>{i.unit_price}</td><td>{i.amount}</td></tr>)}</tbody></table></div>
        {q.data.flags.length > 0 && <div role="alert" className="card border-amber-400"><strong>Please compare with the printed bill</strong>{q.data.flags.map((f) => <div key={f} className="text-sm">{f}</div>)}<p className="text-xs">{q.data.note}</p></div>}
        <button className="btn w-fit" onClick={() => acc.mutate()}>Confirm this bill</button>
      </>}
      {sum.data && <div className="card"><h2 className="font-semibold">Confirmed spending</h2>{Object.entries(sum.data.months).map(([m, v]) => <div key={m}>{m}: ₹{v}</div>)}{sum.data.bills_counted === 0 && <div>No confirmed bills yet.</div>}</div>}
    </div>
  );
}

interface Price { id: string; price_type_label: string; product: string; strength: string; dosage_form: string; pack_size: string; manufacturer: string; amount: string; effective_date: string; source: string; jurisdiction: string; label: string }
export function Market() {
  const qc = useQueryClient();
  const [product, setProduct] = useState("");
  const ad = useQuery({ queryKey: ["adapters"], queryFn: () => api<{ adapters: { id: string; status: string; message: string }[]; price_types: Record<string, string> }>("/market/adapters") });
  const list = useQuery({ queryKey: ["prices", product], queryFn: () => api<{ status: string; prices: Price[]; message: string }>(`/market/prices?product=${encodeURIComponent(product)}`) });
  const [f, setF] = useState({ price_type: "MRP", product: "", dosage_form: "", strength: "", pack_size: "", manufacturer: "", amount: "", effective_date: "", source: "", source_ref: "" });
  const add = useMutation({ mutationFn: () => api("/market/prices", { method: "POST", body: JSON.stringify(f) }), onSuccess: () => qc.invalidateQueries({ queryKey: ["prices"] }) });
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="flex flex-col gap-3">
      <h1 className="text-2xl font-bold">Market information</h1>
      <div className="card text-sm">{ad.data?.adapters.map((a) => <div key={a.id}><strong>{a.id}</strong>: {a.status}</div>)}<p className="text-[var(--muted)]">{ad.data?.adapters[0]?.message}</p></div>
      <input className="field" placeholder="Search product" value={product} onChange={(e) => setProduct(e.target.value)} />
      {list.data?.status === "unavailable" && <div className="card">Unavailable. {list.data.message}</div>}
      {list.data?.prices.map((p) => <div key={p.id} className="card"><strong>{p.product} {p.strength} {p.dosage_form}</strong> · pack {p.pack_size} · {p.manufacturer}<div>₹{p.amount} <em>({p.price_type_label})</em></div><div className="text-xs text-[var(--muted)]">{p.source} · {p.jurisdiction} · effective {p.effective_date} · {p.label}</div></div>)}
      <form className="card grid gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
        <h2 className="font-semibold">Add a price from a document you hold</h2>
        <select className="field" value={f.price_type} onChange={set("price_type")}>{Object.entries(ad.data?.price_types ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        {(["product", "dosage_form", "strength", "pack_size", "manufacturer", "amount", "source", "source_ref"] as const).map((k) => <input key={k} className="field" placeholder={k.replace("_", " ")} value={f[k]} onChange={set(k)} required={k !== "source_ref"} />)}
        <input className="field" type="date" value={f.effective_date} onChange={set("effective_date")} required />
        {add.isError && <p role="alert" className="text-red-600">{(add.error as Error).message}</p>}
        <button className="btn">Save (marked unverified)</button>
      </form>
    </div>
  );
}

export function PairingPanel() {
  const qc = useQueryClient();
  const s = useQuery({ queryKey: ["pair"], queryFn: () => api<{ enabled: boolean; tls_ready: boolean; state: string; message: string | null; devices: { id: string; name: string; revoked: boolean }[] }>("/pairing/status") });
  const refresh = () => qc.invalidateQueries({ queryKey: ["pair"] });
  const en = useMutation({ mutationFn: () => api("/pairing/enable", { method: "POST" }), onSuccess: refresh });
  const kill = useMutation({ mutationFn: () => api("/pairing/disable", { method: "POST" }), onSuccess: refresh });
  const rev = useMutation({ mutationFn: (id: string) => api(`/pairing/devices/${id}`, { method: "DELETE" }), onSuccess: refresh });
  const code = useMutation({ mutationFn: () => api<{ code: string; expires_in_seconds: number; pair_url: string | null }>("/pairing/code", { method: "POST" }) });
  return (
    <div className="card flex flex-col gap-2">
      <h2 className="font-semibold">Phone pairing (private Wi-Fi only)</h2>
      <div>Status: <strong>{s.data?.state === "not_ready" ? "Not Ready" : s.data?.state}</strong></div>
      {s.data?.message && <p className="text-sm text-amber-700">{s.data.message}</p>}
      {en.isError && <p role="alert" className="text-red-600">{(en.error as Error).message}</p>}
      <div className="flex gap-2 flex-wrap">
        {!s.data?.enabled && <button className="btn" disabled={!s.data?.tls_ready} onClick={() => en.mutate()}>Turn on</button>}
        {s.data?.enabled && <button className="btn" onClick={() => code.mutate()}>Create pairing code</button>}
        {s.data?.enabled && <button className="btn btn-ghost" onClick={() => kill.mutate()}>Kill switch: turn off and sign out all phones</button>}
      </div>
      {code.data && <div className="flex flex-col items-center gap-2"><div className="text-3xl tracking-widest font-mono">{code.data.code}</div><div className="text-xs">Valid for {code.data.expires_in_seconds} seconds, one use.</div>{code.data.pair_url && <div className="bg-white p-2"><QRCodeSVG value={code.data.pair_url} size={180} /></div>}</div>}
      {s.data?.devices.map((d) => <div key={d.id} className="flex justify-between items-center gap-2"><span>{d.name}{d.revoked && " (revoked)"}</span>{!d.revoked && <button className="btn btn-ghost" onClick={() => rev.mutate(d.id)}>Revoke</button>}</div>)}
    </div>
  );
}

export function PairPage() {
  const [sp] = useSearchParams();
  const { setUser } = useApp();
  const nav = useNavigate();
  const [code, setCode] = useState(sp.get("code") ?? "");
  const [name, setName] = useState("My phone");
  const [err, setErr] = useState("");
  useEffect(() => { if (location.protocol !== "https:") setErr("This page must be opened over https."); }, []);
  async function go() {
    try { const r = await api<{ csrf_token: string; username: string }>("/pairing/redeem", { method: "POST", body: JSON.stringify({ code, device_name: name }) }); setUser(r.username, r.csrf_token); nav("/"); }
    catch (e) { setErr((e as Error).message); }
  }
  return (
    <div className="card max-w-md mx-auto mt-12 flex flex-col gap-3"><h1 className="text-xl font-bold">Pair this phone</h1>
      <input className="field" inputMode="numeric" maxLength={8} placeholder="8-digit code" value={code} onChange={(e) => setCode(e.target.value)} />
      <input className="field" value={name} onChange={(e) => setName(e.target.value)} aria-label="Device name" />
      {err && <p role="alert" className="text-red-600">{err}</p>}
      <button className="btn" disabled={code.length !== 8} onClick={go}>Pair</button></div>
  );
}
