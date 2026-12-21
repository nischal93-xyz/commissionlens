import { defineConfig, devices } from "@playwright/test";

// The smoke test needs the API (with its simulator) and the UI.
// Locally, Playwright starts both. Set E2E_EXTERNAL=1 to test an already running stack
// (e.g. `docker compose up`), and E2E_BASE_URL to point at it.
const external = process.env.E2E_EXTERNAL === "1";
const python = process.env.CL_PYTHON ?? "../.venv/bin/python";

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
    viewport: { width: 1500, height: 950 },
  },
  webServer: external
    ? undefined
    : [
        {
          command: `${python} -m commissionlens.api --embed-sim --host 127.0.0.1 --port 8000`,
          url: "http://127.0.0.1:8000/health",
          reuseExistingServer: !process.env.CI,
          timeout: 30_000,
        },
        {
          command: "npm run build && npm run start",
          url: "http://localhost:3000",
          reuseExistingServer: !process.env.CI,
          timeout: 180_000,
        },
      ],
});
