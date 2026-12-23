import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, setStepUpHandler } from "../services/api";

const WHY: Record<string, string> = {
  export: "export or back up your data",
  security_settings: "change security settings",
  key_rotation: "rotate this profile's encryption key",
  crypto_erase: "permanently erase this profile's protected data",
};

interface Pending { scope: string; done: (ok: boolean) => void }

/** UNVERIFIED. Mount once inside the signed-in layout. Asks for the password again when the server says a step-up is needed. */
export default function StepUpDialog() {
  const [pending, setPending] = useState<Pending | null>(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setStepUpHandler((scope) => new Promise<boolean>((resolve) => { setPassword(""); setError(""); setPending({ scope, done: resolve }); }));
    return () => setStepUpHandler(null);
  }, []);
  useEffect(() => { if (pending) input.current?.focus(); }, [pending]);

  if (!pending) return null;
  const close = (ok: boolean) => { pending.done(ok); setPending(null); setPassword(""); };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try { await api("/security/step-up", { method: "POST", body: JSON.stringify({ password, scope: pending.scope }) }); close(true); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onKeyDown={(e) => { if (e.key === "Escape") close(false); }}>
      <form role="dialog" aria-modal="true" aria-labelledby="su-title" onSubmit={submit} className="card w-full max-w-sm flex flex-col gap-3">
        <h2 id="su-title" className="text-lg font-bold">Confirm it is you</h2>
        <p className="text-sm">Enter your password to {WHY[pending.scope] ?? "continue"}.</p>
        <label>Password<input ref={input} className="field" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
        {error && <p role="alert" className="text-red-600">{error}</p>}
        <div className="flex gap-2 justify-end">
          <button type="button" className="btn btn-ghost" onClick={() => close(false)}>Cancel</button>
          <button className="btn" disabled={busy || !password}>Continue</button>
        </div>
      </form>
    </div>
  );
}
