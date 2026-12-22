import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import "./styles/index.css";
import { AppProvider, useApp } from "./app/AppContext";
import Shell from "./layouts/Shell";
import Auth from "./pages/Auth";
import Admin from "./pages/Admin";
import { Lab, Rx } from "./pages/Clinical";
import { Cabinet, Exports, Schedule } from "./pages/Plan";
import { BillPage, Market, Packaging, PairPage } from "./pages/Extras";
import Review from "./pages/Review";
import { Dashboard, Library, Upload, Privacy, SettingsPage } from "./pages/Pages";

const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });

function Routed() {
  const { user } = useApp();
  if (!user && location.pathname === "/pair") return <PairPage />;
  if (!user) return <Auth />;
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="library" element={<Library />} />
        <Route path="upload" element={<Upload />} />
        <Route path="review/:docId" element={<Review />} />
        <Route path="admin/datasets" element={<Admin />} />
        <Route path="lab/:docId" element={<Lab />} />
        <Route path="rx/:docId" element={<Rx />} />
        <Route path="schedule" element={<Schedule />} />
        <Route path="cabinet" element={<Cabinet />} />
        <Route path="exports" element={<Exports />} />
        <Route path="packaging/:docId" element={<Packaging />} />
        <Route path="bill/:docId" element={<BillPage />} />
        <Route path="market" element={<Market />} />
        <Route path="privacy" element={<Privacy />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
    </Routes>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <AppProvider><BrowserRouter><Routed /></BrowserRouter></AppProvider>
    </QueryClientProvider>
  </StrictMode>,
);
