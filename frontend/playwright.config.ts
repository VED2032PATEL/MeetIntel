import { defineConfig } from "@playwright/test";

const win = process.platform === "win32";
const python = win ? "..\\.venv\\Scripts\\python.exe" : "../.venv/bin/python";
export default defineConfig({
  testDir: "./e2e", workers: 1, retries: 0,
  use: {
    baseURL: "http://127.0.0.1:15174",
    channel: process.env.MEETINTEL_BROWSER || (win ? "msedge" : "chromium"),
    trace: "retain-on-failure",
  },
  webServer: [
    { command: python + " e2e/server.py", url: "http://127.0.0.1:18161/api/health" },
    { command: "node node_modules/vite/bin/vite.js --port 15174", url: "http://127.0.0.1:15174", env: { MEETINTEL_API_ORIGIN: "http://127.0.0.1:18161" } },
  ],
});
