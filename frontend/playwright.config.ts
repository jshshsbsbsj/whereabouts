/**
 * Playwright E2E config (PRD §38) — OPTIONAL, not part of `npm test`.
 *
 * Status in this repo: @playwright/test is NOT in package.json and no
 * Playwright browsers are installed, so these specs were authored but NOT
 * executed in Batch B-2. To run them:
 *
 *   npm install -D @playwright/test
 *   npx playwright install chromium   # one-time browser download
 *   npx playwright test
 *
 * The specs mock /api/v1 at the network layer (page.route), so only the
 * Vite dev server is needed — no backend, no model weights. The webServer
 * block below starts it (or reuses one already running on 127.0.0.1:5173).
 * Point at an already-running stack instead with:
 *   WHEREABOUTS_E2E_BASE_URL=http://127.0.0.1:5173 npx playwright test
 * (webServer is skipped when that env var is set.)
 *
 * Naming note: specs use *.e2e.ts (matched via testMatch below), NOT
 * *.spec.ts — vite.config.ts has no test.exclude, so Vitest's default
 * include would otherwise collect Playwright specs into `npm test` and
 * fail on the uninstalled @playwright/test import. If the config owner
 * adds `test: { exclude: [..., 'e2e/**'] }` to vite.config.ts, specs can
 * be renamed back to *.spec.ts.
 */
import { defineConfig, devices } from '@playwright/test';

const externalBaseUrl = process.env.WHEREABOUTS_E2E_BASE_URL;

export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.e2e.ts',
  timeout: 30_000,
  expect: { timeout: 5_000 },
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? 'github' : 'list',
  use: {
    baseURL: externalBaseUrl ?? 'http://127.0.0.1:5173',
    trace: 'on-first-retry',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  ...(externalBaseUrl
    ? {}
    : {
        webServer: {
          command: 'npm run dev',
          url: 'http://127.0.0.1:5173',
          reuseExistingServer: true,
          timeout: 60_000,
        },
      }),
});
