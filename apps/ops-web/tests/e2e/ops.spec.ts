import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const UPSTREAM = `http://localhost:${process.env.E2E_UPSTREAM_PORT ?? 3391}`;
// The recorded fixtures were taken at this instant (services/metrics/tests/conftest.py NOW).
const RECORDED_AT = new Date("2026-12-09T11:20:05Z");

async function upstream(control: Record<string, unknown>) {
  const r = await fetch(`${UPSTREAM}/__control`, { method: "POST", body: JSON.stringify(control) });
  expect(r.ok).toBe(true);
}

async function login(page: Page, to = "/") {
  await page.goto(`/giris?geri=${encodeURIComponent(to)}`);
  await page.getByRole("link", { name: "Güvenlik anahtarıyla giriş yap" }).click();
  await page.waitForURL((u) => u.pathname === to);
}

async function expectNoAxeViolations(page: Page) {
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

const SCREENS = [
  { path: "/", title: "İzleme merkezi", ranged: true, headline: /Bugün 42 önvizit tamamlandı/ },
  { path: "/kapasite", title: "Kapasite ve SLO", ranged: true, headline: /./ },
  { path: "/hasta-yuku", title: "Hasta yükü ve tamamlama", ranged: true, headline: /./ },
  { path: "/guvenlik", title: "Güvenlik ve triyaj", ranged: true, headline: /./ },
  { path: "/medlog", title: "Yapay zekâ kayıtları", ranged: true, headline: /./ },
  { path: "/icerik", title: "İçerik sürümleri", ranged: false, headline: /./ },
  { path: "/ses", title: "Ses", ranged: true, headline: /./ },
  { path: "/modeller", title: "Modeller", ranged: false, headline: /./ },
  { path: "/erisim", title: "Erişim", ranged: false, headline: /./ },
  { path: "/api-ayarlari", title: "API ayarları", ranged: false, headline: /./ },
  { path: "/hatalar", title: "Hatalar", ranged: false, headline: /hata türü/ },
];

test.beforeEach(async ({ page }) => {
  await upstream({ variant: "ops" });
  await page.clock.setFixedTime(new Date(RECORDED_AT.getTime() + 60_000));
});

test("headers keep the console out of indexes and frames", async ({ request }) => {
  const r = await request.get("/giris");
  expect(r.headers()["x-robots-tag"]).toContain("noindex");
  expect(r.headers()["content-security-policy"]).toContain("frame-ancestors 'none'");
  const robots = await request.get("/robots.txt");
  expect(await robots.text()).toContain("Disallow: /");
  expect((await request.get("/sitemap.xml")).status()).toBe(404);
});

test("console redirects to login without a session", async ({ page }) => {
  await page.goto("/kapasite");
  await expect(page).toHaveURL(/\/giris/);
  await expect(page.getByRole("heading", { level: 1, name: "İzleme merkezi" })).toBeVisible();
  await expectNoAxeViolations(page);
});

test("login without a security key is refused", async ({ page }) => {
  await upstream({ variant: "ops", amr: ["pwd"] });
  await page.goto("/giris");
  await page.getByRole("link", { name: "Güvenlik anahtarıyla giriş yap" }).click();
  await expect(page).toHaveURL(/neden=anahtar/);
  // Next.js mounts an empty role=alert route announcer; match only the page's own alert.
  await expect(page.getByRole("alert").filter({ hasText: "WebAuthn" })).toBeVisible();
  const cookies = await page.context().cookies();
  expect(cookies.find((c) => c.name === "__Host-ops_session")).toBeUndefined();
});

test("session cookie is host-only, Secure, HttpOnly, SameSite=Strict", async ({ page }) => {
  await login(page);
  const c = (await page.context().cookies()).find((x) => x.name === "__Host-ops_session");
  expect(c).toBeDefined();
  expect(c).toMatchObject({ httpOnly: true, secure: true, sameSite: "Strict", path: "/" });
  expect(c!.domain.startsWith(".")).toBe(false);
});

for (const s of SCREENS) {
  test(`${s.title}: anatomy and accessibility`, async ({ page }) => {
    await login(page, s.path);
    await expect(page.getByRole("heading", { level: 1, name: s.title })).toBeVisible();
    const headline = page.locator("h2.ov-focal__headline");
    await expect(headline).toHaveText(s.headline);
    if (s.ranged) await expect(page.getByRole("radiogroup", { name: "Zaman aralığı" })).toBeVisible();
    await expect(page.getByText(/Kaynak/).first()).toBeVisible();
    await expect(page.locator(".ov-skeleton")).toHaveCount(0, { timeout: 15_000 });
    await expectNoAxeViolations(page);
  });
}

test("empty upstream data stays empty", async ({ page }) => {
  await upstream({ variant: "ops-empty" });
  await login(page);
  await expect(page.locator("h2.ov-focal__headline")).toHaveText("Bugün henüz tamamlanan önvizit yok.");
  await expectNoAxeViolations(page);
});

test("range switch asks the server for the new window", async ({ page }) => {
  await login(page, "/kapasite");
  await page.getByRole("radio", { name: "Hafta" }).click();
  await expect(page).toHaveURL(/aralik=hafta/);
  await expect
    .poll(async () => ((await (await fetch(`${UPSTREAM}/__calls`)).json()) as Array<{ path: string }>).some((c) => c.path.includes("slo?range=week")))
    .toBe(true);
});

test("screenshots", async ({ page }) => {
  await login(page, "/");
  await expect(page.locator(".ov-skeleton")).toHaveCount(0, { timeout: 15_000 });
  await page.screenshot({ path: "tests/screenshots/a1-izleme-merkezi.png", fullPage: true });
  await page.goto("/kapasite");
  await expect(page.locator(".ov-skeleton")).toHaveCount(0, { timeout: 15_000 });
  await page.screenshot({ path: "tests/screenshots/a2-kapasite-slo.png", fullPage: true });
  await page.goto("/modeller");
  await expect(page.locator(".ov-skeleton")).toHaveCount(0, { timeout: 15_000 });
  await page.screenshot({ path: "tests/screenshots/a8-modeller-gpu.png", fullPage: true });
});

test("Modeller at 1280×800: the model registry table stays inside its card", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await login(page, "/modeller");
  const table = page.getByRole("table", { name: "Hatlara göre model ayarları ve kullanım" });
  await expect(table).toBeVisible();
  const card = page.locator("section.ops-card", { has: table });
  const [cb, rb] = [await card.boundingBox(), await page.getByRole("region", { name: "Model kaydı tablosu" }).boundingBox()];
  expect(cb && rb).toBeTruthy();
  expect(rb!.x).toBeGreaterThanOrEqual(cb!.x);
  expect(rb!.x + rb!.width).toBeLessThanOrEqual(cb!.x + cb!.width + 0.5);
  // No page-level horizontal overflow.
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  // The GPU is never terminated by a single click.
  await page.getByRole("button", { name: "Şimdi kapat" }).click();
  await expect(page.getByRole("group", { name: "GPU kapatılsın mı?" })).toBeVisible();
  await expectNoAxeViolations(page);
});

for (const width of [1280, 1920]) {
  test(`İzleme merkezi at ${width} px: the heat map's "Şimdi" label never overlaps an hour tick`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 });
    await login(page, "/");
    const heat = page.locator(".ov-heat").first();
    await expect(heat).toBeVisible();
    const boxes = await heat.locator("text.ov-heat__col").evaluateAll((els) =>
      els.map((e) => {
        const r = e.getBoundingClientRect();
        return { t: e.textContent, l: r.left, r: r.right };
      }),
    );
    expect(boxes.some((b) => b.t?.includes("Şimdi"))).toBe(true);
    for (let i = 0; i < boxes.length; i++)
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i]!;
        const b = boxes[j]!;
        expect(a.r <= b.l || b.r <= a.l, `${a.t} / ${b.t}`).toBe(true);
      }
    if (width === 1920) {
      const main = await page.locator("main").boundingBox();
      expect(main!.width).toBeGreaterThan(1600);
    }
  });
}
