import { defineConfig, devices } from '@playwright/test'

/**
 * End-to-end smoke tests (WBS-10.2, #103). The tests live in tests/e2e/ (course rule). They run
 * against the API of `docker compose up` on port 8000; Playwright starts the Vite dev server,
 * whose proxy forwards /api to it, unless one is already running.
 */
export default defineConfig({
  testDir: '../tests/e2e',
  outputDir: '../tests/e2e/.results',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: [['list'], ['html', { outputFolder: '../tests/e2e/.report', open: 'never' }]],
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
  },
  // NFR-19's widths in Chromium: 360 × 800, 1366 × 768 and 1920 × 1080.
  projects: [
    {
      name: 'phone-360',
      use: { ...devices['Desktop Chrome'], viewport: { width: 360, height: 800 } },
    },
    {
      name: 'desktop-1366',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1366, height: 768 } },
    },
    {
      name: 'desktop-1920',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1920, height: 1080 } },
    },
    // NFR-21: the engines of Firefox and Safari; Chrome and Edge share Chromium's.
    {
      name: 'firefox-1366',
      use: { ...devices['Desktop Firefox'], viewport: { width: 1366, height: 768 } },
    },
    {
      name: 'webkit-1366',
      use: { ...devices['Desktop Safari'], viewport: { width: 1366, height: 768 } },
    },
  ],
  webServer: {
    command: 'npm run dev -- --port 5173 --strictPort',
    url: 'http://localhost:5173',
    reuseExistingServer: true,
    timeout: 60_000,
  },
})
