import { defineConfig, devices } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));

const PORT = 8765;
const backend = resolve(here, "../backend");
const dbDir = mkdtempSync(join(tmpdir(), "mindguard-e2e-"));

export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    timezoneId: "Asia/Kolkata",
    locale: "en-IN",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } } }],
  webServer: {
    // The backend serves the built frontend (frontend/dist) on one origin, as in production.
    command: `${backend}/.venv/bin/uvicorn app.main:app --port ${PORT}`,
    cwd: backend,
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      MINDGUARD_DEMO_MODE: "1",
      // Face check-ins are off by default (ml/reports/face_report.md); switched on here so the
      // camera path, consent and raise-only rule are exercised end to end.
      MINDGUARD_FACE_CHECKINS: "1",
      DATABASE_URL: `sqlite:///${dbDir}/e2e.db`,
      FRONTEND_DIST: resolve(here, "../frontend/dist"),
      ANTHROPIC_API_KEY: "",
    },
  },
});
