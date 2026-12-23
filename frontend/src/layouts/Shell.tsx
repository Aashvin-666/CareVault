import { NavLink, Outlet } from "react-router-dom";
import { Home, FileText, Upload, Shield, Settings, Lock, WifiOff } from "lucide-react";
import { useRegisterSW } from "virtual:pwa-register/react";
import { useApp } from "../app/AppContext";
import { t, type Key } from "../i18n";
import AutoLock from "../components/AutoLock";
import StepUpDialog from "../components/StepUpDialog";

const items: { to: string; icon: typeof Home; key: Key }[] = [
  { to: "/", icon: Home, key: "dashboard" },
  { to: "/library", icon: FileText, key: "library" },
  { to: "/upload", icon: Upload, key: "upload" },
  { to: "/privacy", icon: Shield, key: "privacy" },
  { to: "/settings", icon: Settings, key: "settings" },
];

export default function Shell() {
  const { lang, lock, online } = useApp();
  const { needRefresh: [needRefresh], updateServiceWorker } = useRegisterSW();
  const link = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 min-h-11 px-3 rounded-xl ${isActive ? "bg-teal-700 text-white" : ""}`;
  return (
    <div className="min-h-screen md:flex">
      <aside className="hidden md:flex md:w-60 flex-col gap-1 p-4 border-r border-[var(--line)]">
        <h1 className="text-xl font-bold mb-4 text-[var(--teal)]">CareVault</h1>
        {items.map(({ to, icon: I, key }) => (
          <NavLink key={to} to={to} end={to === "/"} className={link}><I size={20} />{t(lang, key)}</NavLink>
        ))}
        <button className="btn btn-ghost mt-auto flex items-center gap-2" onClick={lock}><Lock size={18} />{t(lang, "logout")}</button>
      </aside>
      <div className="flex-1 min-w-0 pb-20 md:pb-0">
        <header className="flex items-center justify-between gap-2 p-3 md:hidden border-b border-[var(--line)]">
          <strong className="text-[var(--teal)]">CareVault</strong>
          <button className="btn btn-ghost" aria-label={t(lang, "logout")} onClick={lock}><Lock size={18} /></button>
        </header>
        {!online && <div role="status" className="m-3 p-2 rounded-lg bg-amber-100 text-amber-900 flex gap-2 items-center"><WifiOff size={16} />Offline</div>}
        {needRefresh && (
          <div role="alert" className="m-3 card flex items-center justify-between gap-2">
            <span>Update available</span>
            <button className="btn" onClick={() => updateServiceWorker(true)}>Reload</button>
          </div>
        )}
        <main className="p-4 max-w-5xl mx-auto"><Outlet /></main>
        <StepUpDialog />
        <AutoLock />
      </div>
      <nav className="md:hidden fixed bottom-0 inset-x-0 grid grid-cols-5 bg-[var(--card)] border-t border-[var(--line)] safe-bottom">
        {items.map(({ to, icon: I, key }) => (
          <NavLink key={to} to={to} end={to === "/"} aria-label={t(lang, key)}
            className={({ isActive }) => `flex flex-col items-center justify-center min-h-14 text-xs ${isActive ? "text-[var(--teal)] font-bold" : ""}`}>
            <I size={22} />{t(lang, key)}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
