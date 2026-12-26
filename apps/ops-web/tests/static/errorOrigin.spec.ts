import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * "Hata kaynağı" in the static export behind the gateway's rules: the error groups by origin step, a trace's
 * chain and waterfall, WCAG 2.2 AA (axe) and no CSP violation. Made-up spans (tests/fixtures/onprem/steps.json)
 * and a made-up account.
 */
const OUT = join(process.cwd(), "out");
const OPERATOR = "yonetici-a";
const PASSWORD = "deneme parolasi bir iki";
const TRACE = "0af7651916cd43dd8448eb211c80319c";

let server: PanelServer;
let secret: string;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: join(process.cwd(), "tests/fixtures/onprem/settings.json") });
});
test.afterAll(() => server.close());
test.beforeEach(async ({ page }) => {
  server.reset();
  secret = server.addAccount(OPERATOR, ["platform_operator"], { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
});

async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

test("error groups by origin step, then one trace's chain and waterfall", async ({ page }) => {
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(OPERATOR);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  // Six digits send the form by themselves (on-site spec D1): no press of "Giriş yap".
  // The panel opens on Genel bakış (admin redesign, on-site spec 7983156093).
  await expect(page).toHaveURL(`${server.origin}/`);

  await page.getByRole("link", { name: "Hata kaynağı" }).first().click();
  await expect(page).toHaveURL(`${server.origin}/hata-kaynagi/`);
  await expect(page.getByRole("heading", { level: 1, name: "Hata kaynağı" })).toBeVisible();
  const table = page.getByRole("table", { name: "Hata grupları" });
  await expect(table.getByRole("rowheader")).toContainText("adapter.tts");
  await expect(table).toContainText("wire.fields_allowed");
  await axe(page);

  await table.getByRole("link", { name: /İzi aç/ }).click();
  await expect(page).toHaveURL(`${server.origin}/hata-kaynagi/?days=7&trace=${TRACE}`);
  const steps = page.getByRole("list", { name: "Adımlar" });
  await expect(steps.getByRole("listitem")).toHaveCount(4);
  await expect(steps.locator(".onp-waterfall__row--origin")).toContainText("adapter.tts");
  await expect(page.getByRole("list", { name: "Adım zinciri" }).getByRole("listitem")).toHaveText(["api.route", "call.tts", "lane.tts", "adapter.tts"]);
  await expect(page.getByText(`onvizitctl trace explain ${TRACE}`)).toBeVisible();
  await axe(page);
  expect(await page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations)).toEqual([]);
});
