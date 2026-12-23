import { expect, test } from "@playwright/test";

// UNVERIFIED. Runs once per project viewport (360, 390, 430, 768, 1366, 1920 px from playwright.config.ts).
// Overflow, navigation and touch targets are already covered by layout.spec.ts; this adds accessibility checks that need no extra dependency.
// It does NOT replace a screen-reader pass (NVDA / TalkBack) for WCAG 2.2 AA.
const CREDS = { username: "e2e_owner", password: "e2e-password-123" };
const ROUTES = ["/", "/library", "/upload", "/privacy", "/settings", "/schedule", "/cabinet", "/exports"];

async function signIn(page: import("@playwright/test").Page) {
  const r = await page.request.post("/api/v1/auth/setup", { data: CREDS });
  if (!r.ok()) await page.request.post("/api/v1/auth/login", { data: CREDS });
}

for (const path of ROUTES) {
  test(`${path}: controls have names, images have alt text, page has a language and one heading, focus is visible`, async ({ page }) => {
    await signIn(page);
    await page.goto(path); await page.waitForLoadState("networkidle");
    const r = await page.evaluate(() => {
      const unnamed = [...document.querySelectorAll("button, a[href], input, select, textarea")].filter((el) => {
        const e = el as HTMLInputElement;
        const name = (e.getAttribute("aria-label") || e.getAttribute("aria-labelledby") || e.innerText || e.title || (e.labels && e.labels.length ? "x" : "") || e.getAttribute("placeholder") || "").trim();
        return !name && e.type !== "hidden";
      }).length;
      return { unnamed, noAlt: [...document.images].filter((i) => !i.hasAttribute("alt")).length, lang: document.documentElement.lang, h1: document.querySelectorAll("h1").length };
    });
    expect(r.unnamed, "controls without an accessible name").toBe(0);
    expect(r.noAlt, "images without alt").toBe(0);
    expect(r.lang).not.toBe("");
    expect(r.h1).toBeGreaterThanOrEqual(1);
    await page.keyboard.press("Tab");
    const focus = await page.evaluate(() => { const a = document.activeElement as HTMLElement | null; if (!a || a === document.body) return null; const s = getComputedStyle(a); return s.outlineStyle !== "none" || s.boxShadow !== "none"; });
    expect(focus, "first Tab should land on a control with a visible focus style").toBe(true);
  });
}

test("text contrast is at least 4.5:1 and 200% text size does not cause horizontal scrolling", async ({ page }) => {
  await signIn(page); await page.goto("/"); await page.waitForLoadState("networkidle");
  const worst = await page.evaluate(() => {
    const lum = (c: string) => { const m = c.match(/\d+(\.\d+)?/g)!.map(Number).slice(0, 3).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]; };
    const bg = (el: Element): string => { let e: Element | null = el; while (e) { const c = getComputedStyle(e).backgroundColor; if (c && !/rgba\(0, 0, 0, 0\)|transparent/.test(c)) return c; e = e.parentElement; } return "rgb(255,255,255)"; };
    let min = 21;
    document.querySelectorAll("p, li, label, td, h1, h2, h3, button, a").forEach((el) => {
      if (!(el as HTMLElement).innerText?.trim()) return;
      const a = lum(getComputedStyle(el).color), b = lum(bg(el)); const r = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); if (r < min) min = r;
    });
    return min;
  });
  expect(worst).toBeGreaterThanOrEqual(4.5);
  await page.addStyleTag({ content: "html{font-size:200% !important}" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
});

test("prefers-reduced-motion stops infinite animations", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page); await page.goto("/"); await page.waitForLoadState("networkidle");
  const running = await page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running" && (a.effect?.getTiming().iterations ?? 1) === Infinity).length);
  expect(running).toBe(0);
});
