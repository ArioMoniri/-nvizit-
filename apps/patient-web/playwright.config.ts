import { defineConfig, devices } from "@playwright/test";

const PORT = Number(process.env.E2E_PORT ?? 3107);

export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  timeout: 60_000,
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: "off",
    locale: "tr-TR",
    timezoneId: "Europe/Istanbul",
    serviceWorkers: "block",
  },
  projects: [
    {
      name: "booth",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, hasTouch: true },
    },
    // The round-control shape test on WebKit as well (RB-31). Opt-in: `playwright install webkit` and
    // `playwright install-deps webkit` (host libraries) first, then `E2E_WEBKIT=1 pnpm e2e --project=booth-webkit`.
    // CI installs Chromium only. One retry: headless WebKit on Linux sometimes crashes while the page loads.
    ...(process.env.E2E_WEBKIT === "1"
      ? [
          {
            name: "booth-webkit",
            testMatch: /(shape|scroll|notepad|notepadMatch|notepadScroll|tcPaste|tcKeypadMac|glisseProof|glissePaperProof|ownerBundle12|readingVideo|symmetryLogo|tcLipsync|ownerOptionMotion|ownerChoice|ownerScaleTap|ownerIsland)\.spec\.ts$/,
            retries: 1,
            use: { ...devices["Desktop Safari"], viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, hasTouch: true },
          },
        ]
      : []),
  ],
  webServer: {
    // Requires `next build` first (pnpm build). The BFF is never reached upstream: the browser's
    // same-origin API calls are answered from tests/fixtures by route interception.
    command: `pnpm exec next start -p ${PORT}`,
    url: `http://localhost:${PORT}/bff/context`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: { SESSION_SECRET: "e2e-only-cookie-secret-0123456789abcdef" },
  },
});
