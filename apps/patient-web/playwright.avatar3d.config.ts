import { defineConfig, devices } from "@playwright/test";

/**
 * 3D Viva demo checks (.github/workflows/avatar3d-demo.yml): the demo page and the booth with `renderer: "3d"`, in
 * Chromium and WebKit, at a laptop and a kiosk size, with a video of each run. Needs a build with
 * NEXT_PUBLIC_ONVIZIT_AVATAR3D_DEMO=1. CI has no GPU: WebGL runs in software there, so its fps are a floor.
 */
const PORT = Number(process.env.E2E_PORT ?? 3108);
const laptop = { width: 1280, height: 800 };
const kiosk = { width: 1080, height: 1920 };
const chromeArgs = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--autoplay-policy=no-user-gesture-required"];
const only = process.env.AVATAR3D_BROWSERS?.split(",") ?? ["chromium", "webkit"];

export default defineConfig({
  testDir: "tests/avatar3d",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  timeout: 180_000,
  use: { baseURL: `http://localhost:${PORT}`, trace: "off", locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block" },
  projects: [
    ...(only.includes("chromium")
      ? [
          { name: "chromium-laptop", use: { ...devices["Desktop Chrome"], viewport: laptop, deviceScaleFactor: 1, video: { mode: "on" as const, size: laptop }, launchOptions: { args: chromeArgs } } },
          { name: "chromium-kiosk", use: { ...devices["Desktop Chrome"], viewport: kiosk, deviceScaleFactor: 1, hasTouch: true, video: { mode: "on" as const, size: { width: 540, height: 960 } }, launchOptions: { args: chromeArgs } } },
        ]
      : []),
    ...(only.includes("webkit")
      ? [
          { name: "webkit-laptop", use: { ...devices["Desktop Safari"], viewport: laptop, deviceScaleFactor: 1, video: { mode: "on" as const, size: laptop } } },
          { name: "webkit-kiosk", use: { ...devices["Desktop Safari"], viewport: kiosk, deviceScaleFactor: 1, hasTouch: true, video: { mode: "on" as const, size: { width: 540, height: 960 } } } },
        ]
      : []),
  ],
  webServer: {
    command: `pnpm exec next start -p ${PORT}`,
    url: `http://localhost:${PORT}/demo/avatar3d`,
    reuseExistingServer: false,
    timeout: 90_000,
    env: { SESSION_SECRET: "e2e-only-cookie-secret-0123456789abcdef" },
  },
});
