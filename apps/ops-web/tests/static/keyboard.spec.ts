import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { serveRouteFixtures } from "./routeFixtures";
import { CSP_PROBE } from "./staticServer";

/**
 * Keyboard-first (on-site spec 7983156093 D and the owner's request): the main flows of Önvizit Yönetim with the
 * keyboard alone, no mouse anywhere: the sign-in typed from outside the fields (the first character kept, the
 * code sending itself), the search (⌘K) to a single setting, a change saved with Ctrl+S, the shortcuts, the
 * user menu to Çıkış, and the Sorular tabs; plus: no paid-media action anywhere on the pod (on-site P0).
 * The API is the stand-in of tests/static/panelServer.ts; accounts and data are made up.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const OPERATOR = "yonetici-a";
const PASSWORD = "deneme parolasi bir iki";

let server: PanelServer;
let secret: string;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
});
test.afterAll(() => server.close());
test.beforeEach(async ({ page }) => {
  server.reset();
  secret = server.addAccount(OPERATOR, ["platform_operator", "content_author", "clinical_approver", "records_viewer"], { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
  await serveRouteFixtures(page);
});
test.use({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });

/** Signs in with the keyboard alone: the username has the focus, keys typed from the heading land in the next empty field. */
async function keyboardSignIn(page: Page) {
  await page.goto(`${server.origin}/giris/`);
  const user = page.getByLabel("Kullanıcı adı");
  await expect(user).toBeFocused();
  await page.keyboard.type(OPERATOR);
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("Şifre", { exact: true })).toBeFocused();
  await page.keyboard.type(PASSWORD);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Tek kullanımlık kod" })).toBeVisible();
  await expect(page.getByLabel("6 haneli kod")).toBeFocused();
  // Six digits send the form by themselves.
  await page.keyboard.type(totp(secret));
  await expect(page.getByRole("navigation", { name: "Önvizit Yönetim bölümleri" })).toBeVisible({ timeout: 20_000 });
}

test("sign-in from outside the fields: the first key is kept, Tab and Enter advance, the code sends itself", async ({ page }) => {
  await page.goto(`${server.origin}/giris/`);
  await expect(page.getByLabel("Kullanıcı adı")).toBeFocused();
  // The focus off every field (on the heading): a key typed still lands in the first empty field, kept whole.
  await page.getByRole("heading", { level: 1, name: "Giriş" }).evaluate((h) => (h as HTMLElement).focus());
  await page.keyboard.type(OPERATOR);
  await expect(page.getByLabel("Kullanıcı adı")).toHaveValue(OPERATOR);
  await page.getByRole("heading", { level: 1, name: "Giriş" }).evaluate((h) => (h as HTMLElement).focus());
  await page.keyboard.type(PASSWORD);
  await expect(page.getByLabel("Şifre", { exact: true })).toHaveValue(PASSWORD);
  for (const [label, kind] of [["Kullanıcı adı", "username"], ["Şifre", "current-password"]] as const) {
    await expect(page.getByLabel(label, { exact: true })).toHaveAttribute("autocomplete", kind);
  }
  await page.keyboard.press("Enter");
  const code = page.getByLabel("6 haneli kod");
  await expect(code).toBeFocused();
  await expect(code).toHaveAttribute("inputmode", "numeric");
  await expect(code).toHaveAttribute("autocomplete", "one-time-code");
  // Letters are not digits: nothing is taken.
  await page.keyboard.type("ab");
  await expect(code).toHaveValue("");
  await page.keyboard.type(totp(secret));
  await expect(page.getByRole("heading", { level: 1, name: "Genel bakış" })).toBeVisible({ timeout: 20_000 });
});

test("⌘K finds a single setting ('randevu süre') and opens Ayarlar at its field; Ctrl+S saves the change", async ({ page }) => {
  await keyboardSignIn(page);
  await page.keyboard.press("Control+K");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await page.keyboard.type("randevu süre");
  await expect(dialog.getByRole("option", { name: /Randevu servisi süre sınırı/ }).first()).toBeVisible();
  // The settings group comes before the API's groups; the first result is the field.
  for (let i = 0; i < 10; i++) {
    const active = await dialog.locator("[aria-selected='true']").textContent();
    if (active?.includes("Randevu servisi süre sınırı")) break;
    await page.keyboard.press("ArrowDown");
  }
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/ayarlar\/\?hl=setting%3Aappointments\.timeout_ms/);
  await expect(page.getByRole("heading", { level: 2, name: "Randevu servisi" })).toBeVisible();
  const field = page.getByRole("textbox", { name: "Randevu servisi süre sınırı (ms)" });
  await expect(field).toBeVisible();
  await field.focus();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.type("6000");
  const bar = page.getByRole("region", { name: "Kaydet" });
  await expect(bar).toContainText("1 değişiklik kaydedilmedi");
  const saved = page.waitForResponse((r) => r.url().includes("/admin/v1/settings/appointments.timeout_ms") && r.request().method() === "PUT");
  await page.keyboard.press("Control+S");
  expect((await saved).status()).toBe(200);
  await expect(bar).toContainText("1 değişiklik kaydedildi");
});

test("shortcuts and the user menu with the keyboard alone: g + letter, ?, Esc, Hesabım and Çıkış", async ({ page }) => {
  await keyboardSignIn(page);
  await page.locator("body").evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.keyboard.press("g");
  await page.keyboard.press("b");
  await expect(page).toHaveURL(/\/baglantilar\/$/);
  await expect(page.getByRole("heading", { level: 1, name: "Bağlantılar" })).toBeVisible();
  await page.locator("body").evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.keyboard.press("?");
  const help = page.getByRole("dialog", { name: "Klavye kısayolları" });
  await expect(help).toBeVisible();
  await expect(help.getByRole("button", { name: "Kısayolları kapat" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(help).toBeHidden();
  // The user menu: reached with Tab from the skip link, opened with Enter, moved through with the arrows.
  const menu = page.getByRole("button", { name: `Kullanıcı menüsü: ${OPERATOR}` });
  for (let i = 0; i < 60 && !(await menu.evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press("Tab");
  await expect(menu).toBeFocused();
  // Visible focus: the outline is drawn on the focused control.
  expect(await menu.evaluate((el) => getComputedStyle(el).outlineStyle)).not.toBe("none");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("link", { name: "Hesabım" })).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("button", { name: "Çıkış" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/giris\/\?neden=cikis/);
});

test("Sorular: the tabs move with the arrow keys and keep the open one in the address", async ({ page }) => {
  await keyboardSignIn(page);
  await page.goto(`${server.origin}/sorular/`);
  const tab = page.getByRole("tab", { name: "Sorular" });
  await expect(tab).toBeVisible({ timeout: 20_000 });
  await tab.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Kırmızı kurallar" })).toBeFocused();
  await expect(page).toHaveURL(/sekme=kirmizi/);
  await page.keyboard.press("End");
  await expect(page.getByRole("tab", { name: "İmza ve geçmiş" })).toHaveAttribute("aria-selected", "true");
});

test("on-prem P0: no paid-media action, credit line or cloud key field on any page", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => {
    if (/\/catalogue\/media\/(quote|regenerate)/.test(r.url())) asked.push(r.url());
  });
  await keyboardSignIn(page);
  for (const path of ["/", "/sorular/", "/sorular/?sekme=medya", "/baglantilar/", "/formlar/", "/ayarlar/#bolum-sorular-medya"]) {
    await page.goto(`${server.origin}${path}`);
    await expect(page.locator("h1").first()).toBeVisible({ timeout: 20_000 });
    await page.waitForLoadState("networkidle");
    const text = (await page.locator("body").textContent()) ?? "";
    expect(text, path).not.toMatch(/Tümünü: daha yüksek kalitede yeniden üret|Kalanları tamamla|kredi olduğunda|Higgsfield lip-sync/);
    for (const name of ["Sesi yenile", "Videoyu yenile", "Daha yüksek kalitede yeniden üret", "Toplu işlem"]) {
      await expect(page.getByRole("button", { name, exact: true }), `${path}: ${name}`).toHaveCount(0);
    }
    await expect(page.getByLabel(/ElevenLabs|Higgsfield/)).toHaveCount(0);
  }
  await expect(page.getByText("Bulut ses ve video sağlayıcıları bu kurulumda kapalıdır", { exact: false })).toBeVisible();
  expect(asked).toEqual([]);
});
