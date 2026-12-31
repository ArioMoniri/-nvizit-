import { defineConfig, devices } from "@playwright/test";

/**
 * Rain-based host demo (.github/workflows/avatar-rain.yml, side track, off by default): the demo page with the
 * baked Rain figure, in WebKit at the laptop (1440 x 900) and kiosk (1080 x 1920) sizes, a full-size video of
 * each run. Needs a build with NEXT_PUBLIC_ONVIZIT_AVATAR3D_DEMO=1 and public/stage/rain/rain.glb.
 */
const PORT = Number(process.env.E2E_PORT ?? 3109);
const laptop = { width: 1440, height: 900 };
const kiosk = { width: 1080, height: 1920 };

export default defineConfig({
  testDir: "tests/avatar3d",
  testMatch: /rain\.spec\.ts/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  timeout: 240_000,
  use: { baseURL: `http://localhost:${PORT}`, trace: "off", locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block" },
  projects: [
    { name: "webkit-1440x900", use: { ...devices["Desktop Safari"], viewport: laptop, deviceScaleFactor: 1, video: { mode: "on" as const, size: laptop } } },
    { name: "webkit-1080x1920", use: { ...devices["Desktop Safari"], viewport: kiosk, deviceScaleFactor: 1, hasTouch: true, video: { mode: "on" as const, size: kiosk } } },
  ],
  webServer: {
    command: `pnpm exec next start -p ${PORT}`,
    url: `http://localhost:${PORT}/demo/avatar3d`,
    reuseExistingServer: false,
    timeout: 90_000,
    env: { SESSION_SECRET: "e2e-only-cookie-secret-0123456789abcdef" },
  },
});
