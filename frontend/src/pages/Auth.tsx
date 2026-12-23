import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApp } from "../app/AppContext";
import { api } from "../services/api";
import { t } from "../i18n";

export default function Auth() {
  const { lang, setUser } = useApp();
  const status = useQuery({ queryKey: ["auth-status"], queryFn: () => api<{ setup_complete: boolean }>("/auth/status") });
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  if (status.isLoading) return <div className="p-8 animate-pulse">Loading…</div>;
  if (status.isError) return <div className="p-8">Backend unreachable. Run .\run.ps1</div>;
  const first = !status.data?.setup_complete;
  async function submit(e: FormEvent) {
    e.preventDefault(); setErr("");
    try {
      const r = await api<{ username: string; csrf_token: string }>(first ? "/auth/setup" : "/auth/login", { method: "POST", body: JSON.stringify({ username, password }) });
      setUser(r.username, r.csrf_token);
    } catch (x) { setErr((x as Error).message); }
  }
  return (
    <form onSubmit={submit} className="card max-w-md mx-auto mt-16 flex flex-col gap-3">
      <h1 className="text-2xl font-bold">{first ? "Welcome to CareVault" : t(lang, "signIn")}</h1>
      {first && <p>Everything stays on this computer. Create a local account (password at least 10 characters). There is no password recovery.</p>}
      <label>Username<input className="field" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required /></label>
      <label>Password<input className="field" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={first ? "new-password" : "current-password"} minLength={10} required /></label>
      {err && <p role="alert" className="text-red-600">{err}</p>}
      <button className="btn" type="submit">{first ? t(lang, "setup") : t(lang, "signIn")}</button>
    </form>
  );
}
