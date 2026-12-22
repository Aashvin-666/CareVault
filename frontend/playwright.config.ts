import { defineConfig } from "@playwright/test";

const sizes = [
  ["mobile-360", 360, 800], ["mobile-390", 390, 844], ["mobile-430", 430, 932],
  ["tablet-768", 768, 1024], ["desktop-1366", 1366, 768], ["desktop-1920", 1920, 1080],
] as const;

export default defineConfig({
  testDir: "../tests/e2e",
  timeout: 60_000,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:8000", trace: "retain-on-failure" },
  webServer: {
    command: "..\\.venv\\Scripts\\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000",
    cwd: "../backend",
    url: "http://127.0.0.1:8000/api/v1/health",
    reuseExistingServer: false,
    env: { MEDPLAIN_DB_PATH: "storage/e2e.db", MEDPLAIN_KEY_DIR: "storage/e2e-keys", MEDPLAIN_WORKER: "false" },
  },
  projects: sizes.map(([name, width, height]) => ({ name, use: { viewport: { width, height } } })),
});
