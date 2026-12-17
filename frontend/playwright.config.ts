import { defineConfig, devices, type PlaywrightTestOptions } from "@playwright/test";

/** Custom fixture options used by the e2e helpers. */
export interface E2EOptions extends PlaywrightTestOptions {
  apiURL: string;
}

/**
 * End-to-end tests run against a real backend.
 *
 * Set PLAYWRIGHT_BASE_URL and PLAYWRIGHT_API_URL if the app is not on the
 * default local ports. The backend must be running with seeded data.
 */
export default defineConfig<E2EOptions>({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: [["list"]],
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://localhost:5173",
    apiURL: process.env.PLAYWRIGHT_API_URL ?? "http://localhost:8000",
    trace: "on-first-retry",
    screenshot: "off",
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
  ],
  webServer: [
    {
      command: "npm run dev",
      url: "http://localhost:5173",
      reuseExistingServer: true,
      timeout: 120_000,
    },
  ],
});