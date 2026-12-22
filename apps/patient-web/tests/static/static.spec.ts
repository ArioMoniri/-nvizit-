import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { CSP_PROBE, startStaticServer, type StaticServer, type Stub } from "./staticServer";

/** The booth as plain files: it finds its API through /runtime-config.json and runs under a hash-only CSP. */
const OUT = join(process.cwd(), "out");
const context = JSON.parse(readFileSync(join(process.cwd(), "tests/fixtures/context_signed_out.json"), "utf8")) as unknown;

/** The gateway's part, reduced to what the first screen needs. */
const gateway: Stub = (_req, url) => (url.pathname === "/bff/context" ? { status: 200, body: context } : null);

let booth: StaticServer;
let elsewhere: StaticServer;

test.beforeAll(async () => {
  booth = await startStaticServer({ out: OUT, stub: gateway });
  // The same files on another port, told by the config file that the API listens on the first one.
  elsewhere = await startStaticServer({ out: OUT, runtimeConfig: { api_port: booth.port }, connectExtra: () => [booth.origin] });
});
test.afterAll(async () => {
  await booth.close();
  await elsewhere.close();
});
test.beforeEach(() => {
  booth.calls.length = 0;
});

async function open(page: Page, origin: string) {
  const requested: string[] = [];
  page.on("request", (r) => requested.push(new URL(r.url()).pathname));
  await page.addInitScript(CSP_PROBE);
  await page.goto(`${origin}/`);
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
  return requested;
}
const violations = (page: Page) => page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations);

test("loads its runtime config, then talks to its own origin", async ({ page }) => {
  const requested = await open(page, booth.origin);
  expect(requested.indexOf("/runtime-config.json")).toBeGreaterThan(-1);
  expect(requested.indexOf("/runtime-config.json")).toBeLessThan(requested.indexOf("/bff/context"));
  expect(booth.calls).toEqual([{ method: "GET", path: "/bff/context", origin: null }]);
  await expect(page.getByRole("link", { name: "Görevli girişi" })).toHaveAttribute("href", "/bff/auth/login");
  expect(await violations(page)).toEqual([]);
});

test("the same files on another port follow the configured API port", async ({ page }) => {
  // The step tracer's headers go to the booth's own origin only: on another port they would need a CORS
  // preflight the API does not answer (docs/contracts/onprem-v1.md section 17).
  const traced: string[] = [];
  page.on("request", (r) => {
    if (r.url().startsWith(booth.origin) && (r.headers()["traceparent"] || r.headers()["tracestate"])) traced.push(r.url());
  });
  await open(page, elsewhere.origin);
  expect(traced).toEqual([]);
  expect(booth.calls).toEqual([{ method: "GET", path: "/bff/context", origin: elsewhere.origin }]);
  expect(elsewhere.calls).toEqual([]);
  await expect(page.getByRole("link", { name: "Görevli girişi" })).toHaveAttribute("href", `${booth.origin}/bff/auth/login`);
  expect(await violations(page)).toEqual([]);
});

test("the policy is enforced: an injected inline script does not run", async ({ page }) => {
  await open(page, booth.origin);
  await page.evaluate(() => {
    const s = document.createElement("script");
    s.textContent = "window.__injected = true";
    document.head.appendChild(s);
  });
  expect(await page.evaluate(() => (window as unknown as { __injected?: boolean }).__injected)).toBeUndefined();
  expect(await violations(page)).toHaveLength(1);
});
