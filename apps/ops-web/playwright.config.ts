import { defineConfig, devices } from "@playwright/test";

const PORT = Number(process.env.E2E_PORT ?? 3390);
const UPSTREAM = Number(process.env.E2E_UPSTREAM_PORT ?? 3391);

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
  },
  projects: [
    {
      name: "ops",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 },
    },
  ],
  webServer: [
    {
      // Keycloak `ops` realm + services/metrics stand-in, answering from tests/fixtures.
      command: "node tests/e2e/server.mjs",
      url: `http://localhost:${UPSTREAM}/__health`,
      reuseExistingServer: false,
      env: { E2E_UPSTREAM_PORT: String(UPSTREAM) },
    },
    {
      // Requires `pnpm build` first.
      command: `pnpm exec next start -p ${PORT}`,
      url: `http://localhost:${PORT}/robots.txt`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        OPS_PUBLIC_ORIGIN: `http://localhost:${PORT}`,
        OPS_OIDC_ISSUER: `http://localhost:${UPSTREAM}/realms/ops`,
        OPS_OIDC_CLIENT_ID: "ops-console",
        OPS_OIDC_CLIENT_SECRET: "e2e-client-secret",
        OPS_SESSION_SECRET: "e2e-only-session-secret-0123456789abcdef",
        OPS_METRICS_URL: `http://localhost:${UPSTREAM}`,
      },
    },
  ],
});
