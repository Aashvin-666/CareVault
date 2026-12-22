import { expect, test, type Page } from "@playwright/test";

const USER = "e2e_owner";
const PASS = "e2e-password-123";

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Username").fill(USER);
  await page.getByLabel("Password").fill(PASS);
  await page.locator("form").getByRole("button").first().click();
  await expect(page.getByText("Profiles are local data folders")).toBeVisible();
}

const noOverflow = async (page: Page) => {
  const o = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(o).toBeLessThanOrEqual(1);
};

const routes = ["/", "/library", "/upload", "/privacy", "/settings", "/schedule", "/cabinet", "/exports", "/market", "/admin/datasets"];

test.describe("layout and navigation", () => {
  test("no horizontal overflow on any page, light and dark", async ({ page }) => {
    await signIn(page);
    for (const theme of ["light", "dark"]) {
      await page.evaluate((t) => { localStorage.setItem("mp_theme", t); document.documentElement.classList.toggle("dark", t === "dark"); }, theme);
      for (const r of routes) {
        await page.goto(r).catch(() => {});
        if (!(await page.getByText(/MedPlain/).first().isVisible().catch(() => false))) await signIn(page);
        await noOverflow(page);
      }
    }
  });

  test("navigation: bottom nav on mobile, sidebar on tablet and up", async ({ page }) => {
    await signIn(page);
    const w = page.viewportSize()!.width;
    if (w < 768) {
      await expect(page.locator("nav.fixed")).toBeVisible();
      await expect(page.locator("aside")).toBeHidden();
    } else {
      await expect(page.locator("aside")).toBeVisible();
      await expect(page.locator("nav.fixed")).toBeHidden();
    }
    for (const label of ["Documents", "Add", "Privacy", "Settings", "Home"]) {
      await page.getByRole("link", { name: label }).first().click();
    }
  });

  test("touch targets are at least 44px on mobile", async ({ page }) => {
    await signIn(page);
    if (page.viewportSize()!.width >= 768) test.skip();
    const small = await page.$$eval("nav.fixed a, header button, main button, main a.btn", (els) =>
      els.map((e) => e.getBoundingClientRect()).filter((r) => r.width > 0 && (r.height < 43.5 || r.width < 43.5)).length);
    expect(small).toBe(0);
  });

  test("upload control supports camera and gallery selection", async ({ page }) => {
    await signIn(page);
    await page.getByRole("link", { name: "Add" }).first().click();
    const file = page.locator('input[type="file"]');
    await expect(file).toHaveAttribute("capture", "environment");
    await expect(file).toHaveAttribute("accept", /image\/jpeg/);
    await expect(file).toHaveAttribute("accept", /image\/png/);
    await expect(file).toHaveAttribute("accept", /application\/pdf/);
  });

  test("privacy page shows not-ready pairing and disclaimer-free of fake scores", async ({ page }) => {
    await signIn(page);
    await page.getByRole("link", { name: "Privacy" }).first().click();
    await expect(page.getByText("Not Ready").first()).toBeVisible();
    await expect(page.getByText(/health score/i)).toHaveCount(0);
  });

  test("language and mode toggles persist", async ({ page }) => {
    await signIn(page);
    const settingsLink = page.locator('a[href$="settings"]:visible').first();
    await settingsLink.click();
    await page.getByLabel("Language").selectOption("ml");
    await page.getByLabel("Mode").selectOption("caregiver");
    await page.reload();
    await signIn(page);
    await settingsLink.click();
    await expect(page.getByLabel("Language")).toHaveValue("ml");
    await expect(page.getByLabel("Mode")).toHaveValue("caregiver");
  });

  test("logout clears the view", async ({ page }) => {
    await signIn(page);
    await page.getByRole("button", { name: /lock|ലോക്ക്/i }).first().click();
    await expect(page.getByLabel("Password")).toBeVisible();
  });
});
