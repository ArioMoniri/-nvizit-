import { defineConfig, devices } from "@playwright/test";

/**
 * The static export (`out/`, built by scripts/bundle/build_static.sh) served as plain files.
 * Each spec starts its own file server on a free port (tests/static/staticServer.ts): no `next start`.
 */
export default defineConfig({
  testDir: "tests/static",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  timeout: 60_000,
  use: { trace: "off", locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block" },
  projects: [{ name: "static", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 } }],
});
