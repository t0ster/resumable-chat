/// <reference types="node" />
import { defineConfig, devices } from "@playwright/test"

// Two modes:
// - PLAYWRIGHT_BASE_URL set: a stack is already running there (Docker, CI);
//   only run the tests against it.
// - Unset: start an e2e backend and frontend on their own ports against the
//   local Postgres/Redis (credentials from the root .env), with their own
//   database and Redis DB, reset on every run. Dev servers are left alone.
const external = process.env.PLAYWRIGHT_BASE_URL
// Ports for the local e2e servers; override if they're taken on your machine.
const backendPort = Number(process.env.E2E_BACKEND_PORT ?? 8003)
const frontendPort = Number(process.env.E2E_FRONTEND_PORT ?? 3001)

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: process.env.CI ? "blob" : "html",
  use: {
    baseURL: external ?? `http://localhost:${frontendPort}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: external
    ? undefined
    : [
        {
          // Resets the e2e database and Redis DB, creates tables, then serves.
          command: "uv run bash scripts/e2e.sh",
          cwd: "../backend",
          env: {
            POSTGRES_DB: process.env.E2E_POSTGRES_DB ?? "resumable_chat_e2e",
            REDIS_URL: process.env.E2E_REDIS_URL ?? "redis://localhost:6379/14",
            PORT: String(backendPort),
            // Fake model (backend/app/agent/echo_model.py): no key needed.
            LLM_MODEL: "echo",
          },
          url: `http://localhost:${backendPort}/api/v1/utils/health-check/`,
          reuseExistingServer: false,
          timeout: 60_000,
        },
        {
          // The production server (Nitro), built to its own dir so it
          // doesn't touch .output.
          command: "bunx vite build && node .e2e-build/server/index.mjs",
          env: {
            NITRO_OUTPUT_DIR: ".e2e-build",
            PORT: String(frontendPort),
            BACKEND_URL: `http://localhost:${backendPort}`,
          },
          url: `http://localhost:${frontendPort}`,
          reuseExistingServer: false,
          timeout: 60_000,
        },
      ],
})
