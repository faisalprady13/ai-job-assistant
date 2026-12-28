import { defineConfig, devices } from "@playwright/test";

// Runs the real Python server against a SYNTHETIC database + temp config (never your real data).
// Requires the frontend to be built first (npm run build).
const PORT = 8799;
const PY = process.env.PYTHON ?? (process.env.CI ? "python" : "../.venv/bin/python");
const TMP = process.env.RUNNER_TEMP ?? "/tmp";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL: `http://localhost:${PORT}`, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1400, height: 1000 } } }],
  webServer: {
    command:
      `${PY} ../scripts/make_fixture_db.py ${TMP}/jobbot-e2e.db && cp ../config.example.yaml ${TMP}/jobbot-e2e-config.yaml && ` +
      `cd .. && JOBBOT_PORT=${PORT} JOBBOT_DB=${TMP}/jobbot-e2e.db JOBBOT_CONFIG=${TMP}/jobbot-e2e-config.yaml ${PY.replace(/^\.\.\//, "")} -m jobbot.web`,
    url: `http://localhost:${PORT}/api/session`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
