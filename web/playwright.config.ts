import { defineConfig, devices } from "@playwright/test";

// Smoke tests run against the dev server with the OpsPilot API mocked in the browser (page.route),
// so they need no Python, models or keys.
export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  use: { baseURL: "http://localhost:3100", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "node node_modules/next/dist/bin/next dev -p 3100", // no pnpm on PATH needed (corepack setups)
    url: "http://localhost:3100",
    reuseExistingServer: !process.env.CI,
    timeout: 180_000,
  },
});
