import { defineConfig, devices } from "@playwright/test";

/**
 * Visual regression against the built Storybook.
 *   pnpm build-storybook && pnpm test:visual           (compare)
 *   pnpm test:visual:update                            (rewrite baselines)
 * Run with `--trace off`. Uses the preinstalled Chromium; never runs `playwright install`.
 */
export default defineConfig({
  testDir: "tests/visual",
  testMatch: /.*\.visual\.ts$/,
  snapshotPathTemplate: "{testDir}/__screenshots__/{arg}{ext}",
  fullyParallel: true,
  workers: 4,
  reporter: [["list"]],
  timeout: 30_000,
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.01, animations: "disabled", caret: "hide" } },
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://127.0.0.1:6106",
    viewport: { width: 1024, height: 720 },
    deviceScaleFactor: 1,
    reducedMotion: "reduce",
    locale: "tr-TR",
    timezoneId: "Europe/Istanbul",
    trace: "off",
  },
  webServer: {
    command: "node tests/visual/serve.mjs storybook-static 6106",
    url: "http://127.0.0.1:6106/index.json",
    reuseExistingServer: true,
    timeout: 30_000,
  },
});
