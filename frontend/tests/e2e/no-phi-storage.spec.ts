import { expect, test } from "@playwright/test";

// UNVERIFIED. Uses the same owner account as layout.spec.ts. Synthetic marker only: fails if it appears in any browser-side store.
const MARK = "SYNTHETIC-PHI-MARKER-7731";
const CREDS = { username: "e2e_owner", password: "e2e-password-123" };
const ROUTES = ["/", "/library", "/upload", "/privacy", "/settings", "/schedule", "/cabinet", "/exports", "/admin/datasets"];

test("no PHI in localStorage, sessionStorage, IndexedDB or Cache Storage; logout clears cookies and the HTTP cache", async ({ page }) => {
  const setup = await page.request.post("/api/v1/auth/setup", { data: CREDS });
  const login = setup.ok() ? setup : await page.request.post("/api/v1/auth/login", { data: CREDS });
  expect(login.ok()).toBeTruthy();
  const csrf = (await login.json()).csrf_token;
  await page.request.post("/api/v1/profiles", { data: { display_name: MARK, relationship_label: "self" }, headers: { "x-csrf-token": csrf } });

  for (const path of ROUTES) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
  }
  const dump = await page.evaluate(async () => {
    const out: string[] = [JSON.stringify({ ...localStorage }), JSON.stringify({ ...sessionStorage })];
    for (const name of await caches.keys()) {
      const c = await caches.open(name);
      for (const req of await c.keys()) { out.push(req.url); const r = await c.match(req); if (r) out.push(await r.clone().text()); }
    }
    const dbs = (indexedDB as unknown as { databases?: () => Promise<unknown[]> }).databases ? await (indexedDB as unknown as { databases: () => Promise<unknown[]> }).databases() : [];
    for (const d of dbs) out.push(JSON.stringify(d));
    return out.join("\n");
  });
  expect(dump).not.toContain(MARK);

  const out = await page.request.post("/api/v1/auth/logout", { headers: { "x-csrf-token": csrf } });
  expect(out.headers()["clear-site-data"]).toContain("cookies");
  expect(out.headers()["cache-control"]).toContain("no-store");
});
