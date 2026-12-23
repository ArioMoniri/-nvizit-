import { expect, test } from "@playwright/test";
import { join } from "node:path";
import { PANEL_PAGES } from "@/onprem/nav";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { serveRouteFixtures } from "./routeFixtures";
let server: PanelServer;
const W = Number(process.env.RW ?? 1280), H = Number(process.env.RH ?? 800);
test.beforeAll(async () => {
  server = await startPanelServer({ out: join(process.cwd(), "out"), settingsFixture: join(process.cwd(), "tests/fixtures/onprem/settings.json"), previsitFixture: join(process.cwd(), "tests/fixtures/onprem/previsit.json") });
});
test.afterAll(() => server.close());
test.describe.configure({ timeout: 600_000 });
test("review", async ({ browser }) => {
  const secret = server.addAccount("yonetici-a", ["platform_operator", "content_author", "clinical_approver", "records_viewer"], { password: "deneme parolasi bir iki" }).secret!;
  const context = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1, locale: "tr-TR", timezoneId: "Europe/Istanbul" });
  await serveRouteFixtures(context);
  const page = await context.newPage();
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill("yonetici-a");
  await page.getByLabel("Şifre", { exact: true }).fill("deneme parolasi bir iki");
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  await page.waitForURL((u) => !u.pathname.startsWith("/giris"), { timeout: 20_000 });
  await expect(page.locator("h1").first()).toBeVisible({ timeout: 20_000 });
  for (const p of PANEL_PAGES.filter((x) => !process.env.RP || process.env.RP.split(",").includes(x.id))) {
    await page.goto(`${server.origin}${p.href}`);
    await expect(page.locator("h1").first()).toBeVisible({ timeout: 20_000 });
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `/tmp/claude-0/s/054310654522/scratchpad/admin2-review/${W}-${p.id}.png`, fullPage: false });
  }
});
