import { defineConfig } from "@playwright/test";

// Starts the real backend (fake LLM + mock integrations, in-memory DB) and the Vite dev server.
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  use: { baseURL: "http://localhost:5173", trace: "retain-on-failure" },
  webServer: [
    {
      command: `${process.env.PYTHON ?? "python"} -m uvicorn app.api.main:app --port 8000`,
      cwd: "../backend",
      url: "http://localhost:8000/health",
      reuseExistingServer: false, // never test against a stale backend left running on :8000
      timeout: 60_000,
      env: { LLM_MODE: "fake", ROUTING_MODE: "mock", WEATHER_MODE: "mock", WEATHER_ALERTS_MODE: "mock", RESTAURANTS_MODE: "mock", GEMINI_API_KEY: "", ORS_API_KEY: "",
             VISUAL_CROSSING_API_KEY: "", DATABASE_URL: "sqlite+aiosqlite:///:memory:", RATE_LIMIT_PER_MINUTE: "1000" },
    },
    { command: "npm run dev", url: "http://localhost:5173", reuseExistingServer: true, timeout: 60_000 },
  ],
});

