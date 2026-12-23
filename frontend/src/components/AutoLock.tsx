import { useEffect, useRef } from "react";
import { api } from "../services/api";

/** Locks the app (server logout, then reload) after idle time or a long hidden tab. UNVERIFIED: mount once inside the
 *  authenticated layout. Default is 5 minutes; keep it short because the screen may show health data. */
export default function AutoLock({ minutes = 5, hiddenMinutes = 2 }: { minutes?: number; hiddenMinutes?: number }) {
  const idle = useRef<number | undefined>(undefined);
  const hidden = useRef<number | undefined>(undefined);
  useEffect(() => {
    const lock = async () => {
      try { await api("/auth/logout", { method: "POST" }); } catch { /* already signed out */ }
      window.location.replace("/");
    };
    const arm = () => { window.clearTimeout(idle.current); idle.current = window.setTimeout(lock, minutes * 60_000); };
    const vis = () => {
      window.clearTimeout(hidden.current);
      if (document.hidden) hidden.current = window.setTimeout(lock, hiddenMinutes * 60_000); else arm();
    };
    const events = ["pointerdown", "keydown", "touchstart", "scroll"] as const;
    events.forEach((e) => window.addEventListener(e, arm, { passive: true }));
    document.addEventListener("visibilitychange", vis);
    arm();
    return () => {
      events.forEach((e) => window.removeEventListener(e, arm));
      document.removeEventListener("visibilitychange", vis);
      window.clearTimeout(idle.current); window.clearTimeout(hidden.current);
    };
  }, [minutes, hiddenMinutes]);
  return null;
}
