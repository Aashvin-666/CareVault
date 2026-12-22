import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { Lang } from "../i18n";
import { api, setCsrf } from "../services/api";

export type Theme = "light" | "dark" | "system";
export type UiMode = "simple" | "caregiver" | "reviewer";
interface Ctx {
  lang: Lang; setLang: (l: Lang) => void;
  theme: Theme; setTheme: (t: Theme) => void;
  mode: UiMode; setMode: (m: UiMode) => void;
  user: string | null; setUser: (u: string | null, csrf?: string) => void;
  lock: () => Promise<void>;
  profileId: string | null; setProfileId: (p: string) => void;
  online: boolean;
}
const C = createContext<Ctx>(null as unknown as Ctx);
export const useApp = () => useContext(C);
const ls = <T extends string>(k: string, d: T) => (localStorage.getItem(k) as T) ?? d;

export function AppProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [lang, setLang] = useState<Lang>(ls("mp_lang", "en"));
  const [theme, setTheme] = useState<Theme>(ls("mp_theme", "system"));
  const [mode, setMode] = useState<UiMode>(ls("mp_mode", "simple"));
  const [user, setU] = useState<string | null>(null);
  const [profileId, setProfileId] = useState<string | null>(null);
  const [online, setOnline] = useState(navigator.onLine);

  useEffect(() => { localStorage.setItem("mp_lang", lang); document.documentElement.lang = lang; }, [lang]);
  useEffect(() => { localStorage.setItem("mp_mode", mode); document.body.classList.toggle("simple-mode", mode === "simple"); }, [mode]);
  useEffect(() => {
    localStorage.setItem("mp_theme", theme);
    const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("dark", dark);
  }, [theme]);
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false);
    addEventListener("online", on); addEventListener("offline", off);
    return () => { removeEventListener("online", on); removeEventListener("offline", off); };
  }, []);

  const setUser = (u: string | null, csrf?: string) => { setU(u); if (csrf) setCsrf(csrf); };
  const lock = async () => {
    try { await api("/auth/logout", { method: "POST" }); } catch { /* already invalid */ }
    qc.clear(); setCsrf(""); setU(null); setProfileId(null);
  };
  return <C.Provider value={{ lang, setLang, theme, setTheme, mode, setMode, user, setUser, lock, profileId, setProfileId, online }}>{children}</C.Provider>;
}
