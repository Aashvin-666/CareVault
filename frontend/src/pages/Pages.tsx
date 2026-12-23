import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApp } from "../app/AppContext";
import { PairingPanel } from "./Extras";
import { Link, useNavigate } from "react-router-dom";
import { useJobStream } from "../hooks/useJobStream";
import { api, uploadFile, type Doc, type Profile } from "../services/api";
import { t } from "../i18n";

export const DISCLAIMER = "CareVault is an informational document-understanding and organization tool. It does not diagnose diseases, prescribe treatment, modify medication instructions or replace a qualified doctor, pharmacist or healthcare professional. All extracted medical information must be checked against the original document.";
const CATS = ["Lab Report", "Prescription", "Medication List", "Discharge Summary", "Follow-up Note", "Pharmacy Bill", "Hospital Receipt", "Medicine Packaging", "Unknown"];

function useProfiles() {
  const { profileId, setProfileId } = useApp();
  const q = useQuery({ queryKey: ["profiles"], queryFn: () => api<Profile[]>("/profiles") });
  const active = profileId ?? q.data?.[0]?.id ?? null;
  return { ...q, active, setProfileId };
}

function ProfileSwitcher() {
  const { data, active, setProfileId } = useProfiles();
  return (
    <select className="field max-w-xs" aria-label="Profile" value={active ?? ""} onChange={(e) => setProfileId(e.target.value)}>
      {data?.map((p) => <option key={p.id} value={p.id}>{p.display_name}</option>)}
    </select>
  );
}

export function Dashboard() {
  const { lang, mode } = useApp();
  const { data } = useProfiles();
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">{t(lang, "dashboard")}</h1>
      <ProfileSwitcher />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2"><Link className="btn flex items-center justify-center" to="/schedule">Schedule</Link><Link className="btn flex items-center justify-center" to="/cabinet">Cabinet</Link><Link className="btn flex items-center justify-center" to="/exports">Reports</Link><Link className="btn flex items-center justify-center" to="/market">Prices</Link></div>
      <div className="card">Profiles are local data folders on this device, not separate legal identities.</div>
      {mode === "caregiver" && <div className="card">Caregiver overview: {data?.length ?? 0} local profile(s). Adherence and refill alerts arrive in Stage 5.</div>}
      {mode === "reviewer" && <div className="card">Reviewer mode: bounding-box inspection arrives in Stage 2.</div>}
      <p className="text-sm text-[var(--muted)]">{DISCLAIMER}</p>
    </div>
  );
}

export function Library() {
  const { lang } = useApp();
  const { active } = useProfiles();
  const [q, setQ] = useState("");
  const docs = useQuery({ queryKey: ["docs", active, q], enabled: !!active, queryFn: () => api<Doc[]>(`/profiles/${active}/documents?q=${encodeURIComponent(q)}`) });
  return (
    <div className="flex flex-col gap-3">
      <h1 className="text-2xl font-bold">{t(lang, "library")}</h1>
      <input className="field" placeholder="Search" aria-label="Search documents" value={q} onChange={(e) => setQ(e.target.value)} />
      {docs.isLoading && <div className="card animate-pulse h-16" />}
      {docs.data?.length === 0 && <div className="card">No documents yet. Use Add to register one.</div>}
      {docs.data?.map((d) => (
        <Link key={d.id} to={`/review/${d.id}`} className="card block min-h-11"><strong>{d.title}</strong><div className="text-sm text-[var(--muted)]">{d.category} · {d.status.replaceAll("_", " ")}</div></Link>
      ))}
    </div>
  );
}

export function Upload() {
  const { lang } = useApp();
  const { active } = useProfiles();
  const qc = useQueryClient();
  const nav = useNavigate();
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("Unknown");
  const [file, setFile] = useState<File | null>(null);
  const [docId, setDocId] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const jobs = useJobStream(!!jobId);
  const job = jobId ? jobs[jobId] : undefined;
  const m = useMutation({
    mutationFn: () => uploadFile(active!, file!, category, title),
    onSuccess: (r) => { setDocId(r.document_id); setJobId(r.job_id); qc.invalidateQueries({ queryKey: ["docs"] }); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); m.mutate(); };
  return (
    <form onSubmit={submit} className="card flex flex-col gap-3 max-w-lg">
      <h1 className="text-2xl font-bold">{t(lang, "upload")}</h1>
      <p className="text-sm text-[var(--muted)]">PDF, JPG, PNG or WEBP. Files stay on this computer.</p>
      <label>File<input className="field py-2" type="file" accept="application/pdf,image/jpeg,image/png,image/webp" capture="environment" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required /></label>
      <label>Title (optional)<input className="field" value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <label>Category<select className="field" value={category} onChange={(e) => setCategory(e.target.value)}>{CATS.map((c) => <option key={c}>{c}</option>)}</select></label>
      {m.isError && <p role="alert" className="text-red-600">{(m.error as Error).message}</p>}
      {m.isPending && <p role="status">Uploading…</p>}
      {job && (
        <div role="status">
          <div>Stage: {job.stage} ({job.status})</div>
          <progress className="w-full" max={100} value={job.progress} />
          {job.status === "failed" && <p className="text-red-600">Could not read text ({job.error_category}). Your file is saved.</p>}
        </div>
      )}
      {docId && job?.status !== "running" && job?.status !== "queued" && <button type="button" className="btn" onClick={() => nav(`/review/${docId}`)}>Open review</button>}
      <button className="btn" disabled={m.isPending || !active || !file}>Upload</button>
    </form>
  );
}

function Consent() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["consent"], queryFn: () => api<{ enabled: boolean; sends: string }>("/settings/external-lookups") });
  const m = useMutation({ mutationFn: (enabled: boolean) => api("/settings/external-lookups", { method: "PUT", body: JSON.stringify({ enabled }) }), onSuccess: () => qc.invalidateQueries({ queryKey: ["consent"] }) });
  return (
    <div className="card flex items-center justify-between gap-3">
      <div><strong>Online medicine reference lookups</strong><div className="text-sm text-[var(--muted)]">Off by default. When on, only ingredient names are sent to US public databases (RxNorm, openFDA, DailyMed). No documents or personal details leave this computer.</div></div>
      <button className={q.data?.enabled ? "btn" : "btn btn-ghost"} role="switch" aria-checked={!!q.data?.enabled} onClick={() => m.mutate(!q.data?.enabled)}>{q.data?.enabled ? "On" : "Off"}</button>
    </div>
  );
}

export function Privacy() {
  const s = useQuery({ queryKey: ["sec"], queryFn: () => api<Record<string, string | boolean>>("/security/status") });
  return (
    <div className="flex flex-col gap-3">
      <h1 className="text-2xl font-bold">Privacy &amp; Security</h1>
      <div className="card">
        {s.data && Object.entries(s.data).map(([k, v]) => <div key={k} className="flex justify-between gap-2 py-1"><span>{k}</span><span>{String(v)}</span></div>)}
      </div>
      <Consent />
      <PairingPanel />
      <div className="card">Mobile pairing: <strong>Not Ready</strong> (local HTTPS not configured).</div>
    </div>
  );
}

export function SettingsPage() {
  const { lang, setLang, theme, setTheme, mode, setMode } = useApp();
  return (
    <div className="flex flex-col gap-3 max-w-md">
      <h1 className="text-2xl font-bold">{t(lang, "settings")}</h1>
      <label>Language<select className="field" value={lang} onChange={(e) => setLang(e.target.value as "en" | "ml")}><option value="en">English</option><option value="ml">മലയാളം</option></select></label>
      <label>Theme<select className="field" value={theme} onChange={(e) => setTheme(e.target.value as "light" | "dark" | "system")}><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
      <Link className="btn btn-ghost flex items-center" to="/admin/datasets">Datasets &amp; Diagnostics</Link>
      <label>Mode<select className="field" value={mode} onChange={(e) => setMode(e.target.value as "simple" | "caregiver" | "reviewer")}><option value="simple">Simple</option><option value="caregiver">Caregiver</option><option value="reviewer">Reviewer</option></select></label>
    </div>
  );
}
