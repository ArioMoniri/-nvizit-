import { expect, test, type Page } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { CSP_PROBE, startStaticServer, type StaticServer, type Stub } from "./staticServer";

/** The console as plain files: the browser asks the gateway for the session and the data; hash-only CSP. */
const OUT = join(process.cwd(), "out");
const FIXTURES = join(process.cwd(), "tests/fixtures/ops");

/** Same mapping as tests/e2e/server.mjs: /bff/ops/<name>?range=<r> → <name>-<r>.json. */
function fixtureName(url: URL): string {
  const path = url.pathname.replace("/bff/ops/", "");
  if (path.endsWith("/diff")) return "pack-diff";
  const range = url.searchParams.get("range");
  const panel = url.searchParams.get("panel");
  if (panel) return `${path}-${panel}-${range ?? "24h"}`;
  return range ? `${path}-${range}` : path.replace("/", "-");
}

let signedIn = true;
/** The gateway's part: who is signed in, and the recorded /ops/v1 envelopes. */
const gateway: Stub = (_req, url) => {
  const unauthorized = { status: 401, body: { error: { code: "unauthorized", message_tr: "Oturumunuz sona erdi.", retryable: false } } };
  if (url.pathname === "/bff/session") return signedIn ? { status: 200, body: { name: "Operatör Deneme", roles: ["platform_operator"] } } : unauthorized;
  if (!url.pathname.startsWith("/bff/ops/")) return null;
  if (!signedIn) return unauthorized;
  const file = join(FIXTURES, `${fixtureName(url)}.json`);
  if (!existsSync(file)) return { status: 404, body: { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } } };
  return { status: 200, body: JSON.parse(readFileSync(file, "utf8")) as unknown };
};

let server: StaticServer;
test.beforeAll(async () => {
  server = await startStaticServer({ out: OUT, stub: gateway });
});
test.afterAll(() => server.close());
test.beforeEach(() => {
  signedIn = true;
  server.calls.length = 0;
});

const violations = (page: Page) => page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations);

test("shows the console after asking the gateway who is signed in", async ({ page }) => {
  await page.addInitScript(CSP_PROBE);
  await page.goto(`${server.origin}/`);
  await expect(page.getByText("Operatör Deneme")).toBeVisible();
  await expect(page.getByText("Platform operatörü")).toBeVisible();
  expect(server.calls[0]).toEqual({ method: "GET", path: "/bff/session", origin: null });
  await expect.poll(() => server.calls.some((c) => c.path === "/bff/ops/health")).toBe(true);
  expect(await violations(page)).toEqual([]);
});

test("every console page in the pod's export is a file that loads under the hash-only policy", async ({ page }) => {
  await page.addInitScript(CSP_PROBE);
  for (const path of ["arastirma", "sorular", "icd"]) {
    // Without the trailing slash, as the sidebar links are written: the file server redirects to the directory.
    await page.goto(`${server.origin}/${path}`);
    await expect(page).toHaveURL(`${server.origin}/${path}/`);
    await expect(page.locator(`.ops-sidebar__link.is-active[href="/${path}"]`)).toBeVisible();
    await expect(page.locator("#icerik-ana h1")).toBeVisible();
    expect(await violations(page), path).toEqual([]);
  }
  // On-site spec A: the cloud console's own screens are not in the pod's export (the server build keeps them).
  for (const path of ["kapasite", "hasta-yuku", "guvenlik", "hatalar", "medlog", "icerik", "ses", "modeller", "erisim", "api-ayarlari"]) {
    const answer = await page.goto(`${server.origin}/${path}/`);
    expect(answer?.status(), path).toBe(404);
  }
});

test("without a session the browser goes to the login page and shows nothing of the console", async ({ page }) => {
  signedIn = false;
  await page.addInitScript(CSP_PROBE);
  await page.goto(`${server.origin}/sorular/`);
  await expect(page).toHaveURL(`${server.origin}/giris/?neden=sure&geri=%2Fsorular%2F`);
  await expect(page.getByRole("alert").filter({ hasText: "Oturumunuz sona erdi" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Güvenlik anahtarıyla giriş yap" })).toHaveAttribute("href", "/bff/auth/login?geri=%2Fsorular%2F");
  await expect(page.locator(".ops-sidebar")).toHaveCount(0);
  expect(server.calls.every((c) => c.path === "/bff/session")).toBe(true);
  expect(await violations(page)).toEqual([]);
});
