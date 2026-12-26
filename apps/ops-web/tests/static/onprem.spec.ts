import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * The on-prem admin panel as plain files behind the pod's gateway rules: sign-in with a password and a
 * one-time code, a settings change, sign-out, and what a refused sign-in looks like. The API is the
 * stand-in of tests/static/panelServer.ts. Accounts and passwords are made up for the tests.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const OPERATOR = "yonetici-a";
const PASSWORD = "deneme parolasi bir iki";
const NEW_PASSWORD = "baska deneme parolasi uc";
/** Set to a directory to keep screenshots of the main screens (2x). */
const SHOTS = process.env.ONVIZIT_ADMIN_SHOTS;

let server: PanelServer;
let secret: string;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.beforeEach(async ({ page }) => {
  server.reset();
  secret = server.addAccount(OPERATOR, ["platform_operator"], { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
});
test.use({ deviceScaleFactor: SHOTS ? 2 : 1 });

/** The panel's own alert; the framework's route announcer is an (empty) alert as well. */
const alertOf = (page: Page) => page.locator("#icerik-ana").getByRole("alert");
const violations = (page: Page) => page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations);
const shot = async (page: Page, name: string, fullPage = true) => {
  if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage });
};
async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

async function credentials(page: Page, username: string, password: string) {
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Devam" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Tek kullanımlık kod" })).toBeVisible();
}

async function signIn(page: Page, username = OPERATOR, password = PASSWORD, code = totp(secret)) {
  await credentials(page, username, password);
  await page.getByLabel("6 haneli kod").fill(code);
  // Six digits send the form by themselves (on-site spec D1): no press of "Giriş yap".
}

test("sign-in, one-time code, a settings change and sign-out", async ({ page, context }) => {
  // Three axe passes and the settings sub-navigation: more than the default minute on a busy runner.
  test.setTimeout(150_000);
  await page.goto(`${server.origin}/`);
  // No session: the shell sends the browser to the sign-in page and shows nothing of the panel.
  await expect(page).toHaveURL(`${server.origin}/giris/?neden=sure`);
  await expect(page.getByRole("heading", { level: 1, name: "Giriş" })).toBeVisible();
  await expect(page.locator(".ops-sidebar")).toHaveCount(0);
  await expect(page.getByRole("note", { name: "Uyarı" })).toContainText("şifrelenmemiş bağlantı (HTTP)");
  await axe(page);
  await shot(page, "01-sign-in");

  await credentials(page, OPERATOR, PASSWORD);
  // Nothing was sent yet: the password and the code go to the API together.
  expect(server.calls.some((c) => c.path.endsWith("/auth/login"))).toBe(false);
  await axe(page);
  await shot(page, "02-one-time-code");
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  // Six digits send the form by themselves (on-site spec D1): no press of "Giriş yap".

  // The panel opens on Genel bakış; Kurulum › Ayarlar is one click away.
  await expect(page).toHaveURL(`${server.origin}/`);
  await expect(page.getByRole("heading", { level: 1, name: "Genel bakış" })).toBeVisible();
  await page.getByRole("link", { name: "Ayarlar" }).click();
  await expect(page).toHaveURL(`${server.origin}/ayarlar/`);
  await expect(page.getByRole("heading", { level: 1, name: "Ayarlar" })).toBeVisible();
  await expect(page.getByRole("button", { name: `Kullanıcı menüsü: ${OPERATOR}` })).toBeVisible();
  await expect(page.getByText("Platform operatörü")).toBeVisible();

  // The session is the API's HttpOnly cookie; the page keeps no token anywhere a script could read.
  const cookie = (await context.cookies()).find((c) => c.name === "onvizit_admin");
  expect(cookie).toMatchObject({ httpOnly: true, sameSite: "Strict", path: "/" });
  const stored = await page.evaluate(() => JSON.stringify([Object.entries(window.localStorage), Object.entries(window.sessionStorage), document.cookie]));
  expect(stored).not.toContain(cookie!.value);
  expect(stored).not.toMatch(/[0-9a-f]{64}/);

  // On-site spec C2: one section at a time from the left sub-menu (three groups); the first section opens.
  const groups = page.getByRole("navigation", { name: "Ayar bölümleri" });
  const section = (name: RegExp) => groups.getByRole("link", { name }).click();
  await expect(groups.getByRole("link", { name: /^Randevu servisi/ })).toHaveAttribute("aria-current", "true");
  await expect(page.getByRole("heading", { level: 2, name: "Randevu servisi", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Model", exact: true })).toBeHidden();
  // A search looks in every section; "only changed" keeps the settings off their default.
  const search = page.getByRole("searchbox", { name: "Ayarlarda ara" });
  await search.fill("konuşma hızı");
  await expect(page.locator('[data-key="voice.rate_default"]')).toBeVisible();
  await expect(page.locator('[data-key="access.booth_port"]')).toBeHidden();
  await search.fill("");
  await page.getByLabel("Yalnızca varsayılandan farklı olanlar").check();
  await expect(page.locator(".onp-row2:not(:has(.onp-chip2--on))")).toHaveCount(0);
  await page.getByLabel("Yalnızca varsayılandan farklı olanlar").uncheck();
  // A setting applied at a restart says so, and a read-only one cannot be typed into.
  await section(/^Erişim/);
  await expect(page).toHaveURL(/#bolum-erisim$/);
  const port = page.locator('[data-key="access.booth_port"]');
  await expect(port).toContainText("yeniden başlatma ister");
  await expect(port.locator("input")).toBeDisabled();
  await expect(page.locator('[data-key="voice.rate_default"]')).toBeHidden();
  await axe(page);
  // Each field: its label, one help line, its bounds, and the key and default under "Teknik ayrıntı".
  await section(/^Ses ve maskot/);
  const rate = page.locator('[data-key="voice.rate_default"]');
  await expect(rate).toContainText("Varsayılan konuşma hızı");
  await expect(rate).toContainText("0,5 ile 2 arasında");
  await rate.getByText("Teknik ayrıntı").click();
  await expect(rate.locator(".onp-tech__list")).toContainText("voice.rate_default");
  await axe(page);
  await shot(page, "04-settings", false);

  // Out of bounds is caught on the page; nothing is sent. Every change goes through the one save bar.
  const bar = page.getByRole("region", { name: "Kaydet" });
  const before = server.calls.length;
  await rate.getByRole("textbox").fill("3");
  await bar.getByRole("button", { name: "Kaydet" }).click();
  await expect(rate.getByRole("alert")).toHaveText("En çok 2 olmalı.");
  expect(server.calls.length).toBe(before);

  await rate.getByRole("textbox").fill("1.4");
  await expect(bar).toContainText("1 değişiklik kaydedilmedi");
  await page.keyboard.press("Control+s");
  await expect(bar.getByRole("status")).toContainText("1 değişiklik kaydedildi");
  await expect(rate).toContainText("varsayılandan farklı");
  expect(server.settings().values["voice.rate_default"]).toBe(1.4);
  expect(server.settings().version).toBe(1);
  const put = server.calls.find((c) => c.method === "PUT");
  expect(put).toEqual({ method: "PUT", path: "/admin/v1/settings/voice.rate_default", csrf: true });

  // A change made in another session meanwhile: the save is refused, the current values arrive, the draft stays.
  await section(/^Sunucu ve ekip arkadaşı/);
  const mode = page.locator('[data-key="colleague.mode"]');
  server.changeElsewhere("pen_sound.volume", 0.3);
  // colleague.mode defaults to video (owner request 2026-12-23, "video and voice for Viva and Vida").
  await expect(mode.getByRole("combobox")).toHaveValue("video");
  await mode.getByRole("combobox").selectOption("off");
  await bar.getByRole("button", { name: "Kaydet" }).click();
  await expect(mode.getByRole("alert")).toContainText("başka bir oturumda değişti");
  await expect(mode.getByRole("combobox")).toHaveValue("off");
  await section(/^Ses ve maskot/);
  await expect(page.locator('[data-key="pen_sound.volume"]').getByRole("textbox")).toHaveValue("0.3");
  await section(/^Sunucu ve ekip arkadaşı/);
  await bar.getByRole("button", { name: "Kaydet" }).click();
  await expect(bar.getByRole("status")).toContainText("1 değişiklik kaydedildi");
  expect(server.settings().values["colleague.mode"]).toBe("off");

  // The user menu at the top right signs out (on-site spec B).
  await page.getByRole("button", { name: /^Kullanıcı menüsü/ }).click();
  await page.getByRole("button", { name: "Çıkış" }).click();
  await expect(page).toHaveURL(`${server.origin}/giris/?neden=cikis`);
  await expect(page.getByRole("status")).toHaveText("Çıkış yaptınız.");
  expect((await context.cookies()).find((c) => c.name === "onvizit_admin")).toBeUndefined();
  // The session is gone on the server too: the panel does not open again.
  await page.goto(`${server.origin}/ayarlar/`);
  await expect(page).toHaveURL(`${server.origin}/giris/?neden=sure&geri=%2Fayarlar%2F`);
  expect(await violations(page)).toEqual([]);
});

test("sign-in by keyboard alone: the fields in order, a pasted code in the six boxes, Enter to sign in", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto(`${server.origin}/giris/`);
  // On-site spec D1: each step puts the focus in its first empty field.
  await expect(page.getByLabel("Kullanıcı adı")).toBeFocused();
  await page.keyboard.type(OPERATOR);
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("Şifre", { exact: true })).toBeFocused();
  await page.keyboard.type(PASSWORD);
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Devam" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Tek kullanımlık kod" })).toBeVisible();
  const code = page.getByLabel("6 haneli kod");
  await expect(code).toBeFocused();
  await axe(page);
  const now = totp(secret);
  await page.evaluate((text) => navigator.clipboard.writeText(text), `${now.slice(0, 3)} ${now.slice(3)}`);
  // A pasted code fills the six boxes and, complete, signs in by itself.
  await page.keyboard.press("ControlOrMeta+V");
  await expect(page).toHaveURL(`${server.origin}/`);
});

test("a wrong password, a wrong code and an unknown account get the same answer", async ({ page }) => {
  const answers: string[] = [];
  for (const [username, password, code] of [
    [OPERATOR, "yanlis-bir-deneme-parolasi", totp(secret)],
    [OPERATOR, PASSWORD, "000000"],
    ["olmayan-hesap", PASSWORD, totp(secret)],
  ] as const) {
    await page.goto(`${server.origin}/giris/`);
    await signIn(page, username, password, code);
    const alert = alertOf(page);
    await expect(alert).toContainText("Kullanıcı adı, şifre veya kod hatalı.");
    await expect(alert).toBeFocused();
    answers.push((await alert.textContent()) ?? "");
    // Back at the first step with an empty password; the panel stays closed.
    await expect(page.getByRole("heading", { level: 1, name: "Giriş" })).toBeVisible();
    await expect(page.getByLabel("Şifre", { exact: true })).toHaveValue("");
    await expect(page.locator(".ops-sidebar")).toHaveCount(0);
  }
  expect(new Set(answers).size).toBe(1);
  await axe(page);
  expect(await violations(page)).toEqual([]);
});

test("after repeated failures the hold is explained, and the right password does not get through", async ({ page }) => {
  await page.goto(`${server.origin}/giris/`);
  for (let n = 0; n < 5; n += 1) {
    await signIn(page, OPERATOR, "yanlis-bir-deneme-parolasi");
    await expect(alertOf(page)).toContainText("Kullanıcı adı, şifre veya kod hatalı.");
  }
  await signIn(page);
  await expect(alertOf(page)).toHaveText("Çok fazla hatalı deneme yapıldı. Giriş 15 dakika süreyle durduruldu; süre dolunca yeniden deneyin.");
  await expect(page).toHaveURL(`${server.origin}/giris/`);
  await axe(page);
  await shot(page, "06-sign-in-held");
});

test("first sign-in: one-time password, authenticator setup, own password", async ({ page }) => {
  const { oneTimePassword } = server.addAccount("yonetici-b", ["platform_operator"], { enrolled: false });
  await page.goto(`${server.origin}/giris/`);
  await credentials(page, "yonetici-b", oneTimePassword!);
  await page.getByRole("button", { name: "Tek kullanımlık şifrenizle başlayın" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "İlk giriş: şifre ve doğrulama kodu" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Doğrulama uygulaması için kare kod" })).toBeVisible();
  const key = (await page.locator(".onp-secret").textContent())!.replace(/\s/g, "");
  expect(key).toBe(server.secretOf("yonetici-b"));
  await axe(page);
  await shot(page, "03-first-sign-in");

  await page.getByLabel("Yeni şifre", { exact: true }).fill("kisa");
  await page.getByLabel("Yeni şifre (tekrar)").fill("kisa");
  await page.getByLabel("6 haneli kod").fill(totp(key));
  await page.getByRole("button", { name: "Kaydet ve paneli aç" }).click();
  await expect(alertOf(page)).toHaveText("Şifre en az 14 karakter olmalı.");

  await page.getByLabel("Yeni şifre", { exact: true }).fill(NEW_PASSWORD);
  await page.getByLabel("Yeni şifre (tekrar)").fill(NEW_PASSWORD);
  await page.getByLabel("6 haneli kod").fill(totp(key));
  await page.getByRole("button", { name: "Kaydet ve paneli aç" }).click();
  await expect(page).toHaveURL(`${server.origin}/`);
  await expect(page.getByRole("button", { name: "Kullanıcı menüsü: yonetici-b" })).toBeVisible();
  expect(await violations(page)).toEqual([]);
});

test("an ended session returns to the sign-in page and then to the page that was open", async ({ page }) => {
  await page.goto(`${server.origin}/hesaplar/`);
  await signIn(page);
  await expect(page).toHaveURL(`${server.origin}/hesaplar/`);
  await expect(page.getByRole("heading", { level: 1, name: "Hesaplar" })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: /yonetici-a/ })).toBeVisible();

  server.expireSessions();
  await page.getByLabel("Kullanıcı adı", { exact: true }).fill("denetci-a");
  await page.getByRole("button", { name: "Hesap ekle" }).click();
  await expect(page).toHaveURL(`${server.origin}/giris/?neden=sure&geri=%2Fhesaplar%2F`);
  await expect(page.getByRole("status")).toContainText("Oturumunuz sona erdi.");
  await signIn(page);
  await expect(page).toHaveURL(`${server.origin}/hesaplar/`);
  expect(await violations(page)).toEqual([]);
});

test("accounts: add one, hand over the one-time password, close and reopen", async ({ page }) => {
  await page.goto(`${server.origin}/hesaplar/`);
  await signIn(page);
  await expect(page.getByRole("rowheader", { name: /yonetici-a/ })).toContainText("siz");

  await page.getByLabel("Kullanıcı adı", { exact: true }).fill("denetci-a");
  await page.getByRole("checkbox", { name: "Platform operatörü" }).uncheck();
  await page.getByRole("checkbox", { name: "Denetçi", exact: true }).check();
  await page.getByRole("button", { name: "Hesap ekle" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "denetci-a için tek kullanımlık şifre" })).toBeVisible();
  const oneTime = (await page.getByTestId("one-time-password").textContent())!;
  expect(oneTime.length).toBeGreaterThanOrEqual(20);
  await expect(page.getByRole("row", { name: /denetci-a/ })).toContainText("İlk giriş bekleniyor");
  await axe(page);
  await shot(page, "05-accounts");
  await page.getByRole("button", { name: "Şifreyi teslim ettim, kapat" }).click();
  await expect(page.getByTestId("one-time-password")).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText(oneTime);

  await page.getByRole("button", { name: "Kapat: denetci-a" }).click();
  await page.getByRole("button", { name: "Evet, uygula" }).click();
  await expect(page.getByRole("status")).toHaveText("denetci-a hesabı kapatıldı.");
  await expect(page.getByRole("row", { name: /denetci-a/ })).toContainText("Kapalı");
  await page.getByRole("button", { name: "Aç: denetci-a", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("denetci-a hesabı açıldı");
  // Nobody closes their own account from the list.
  await expect(page.getByRole("button", { name: "Kapat: yonetici-a" })).toHaveCount(0);
  expect(await violations(page)).toEqual([]);
});

test("an auditor sees what the role covers, read-only, in the chosen language", async ({ page }) => {
  const auditor = server.addAccount("denetci-b", ["auditor"], { password: PASSWORD });
  await page.goto(`${server.origin}/giris/`);
  await page.getByRole("button", { name: "English" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await page.getByLabel("Username").fill("denetci-b");
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Continue" }).click();
  // Six digits sign in by themselves (on-site spec D1).
  await page.getByLabel("6-digit code").fill(totp(auditor.secret!));

  await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
  await expect(page.getByRole("note").filter({ hasText: "cannot change the settings" })).toBeVisible();
  await page.getByRole("navigation", { name: "Settings sections" }).getByRole("link", { name: /^Voice and mascot/ }).click();
  await expect(page.locator('[data-key="voice.rate_default"]').getByRole("textbox")).toBeDisabled();
  await expect(page.getByRole("button", { name: /^Save/ })).toHaveCount(0);
  await axe(page);

  await page.getByRole("link", { name: "Accounts" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Accounts" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add account" })).toHaveCount(0);
  await expect(page.getByRole("columnheader", { name: "Actions" })).toHaveCount(0);

  // A role outside account management does not get the link, and the address alone opens nothing.
  await page.getByRole("button", { name: /^User menu: denetci-b/ }).click(); // the user menu at the top right
  await page.getByRole("button", { name: "Sign out" }).click();
  const author = server.addAccount("icerik-a", ["content_author"], { password: PASSWORD });
  await page.getByLabel("Username").fill("icerik-a");
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("6-digit code").fill(totp(author.secret!));
  await expect(page.getByRole("link", { name: "Settings" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Accounts" })).toHaveCount(0);
  await page.goto(`${server.origin}/hesaplar/`);
  await expect(alertOf(page)).toContainText("You may not open this page");
  expect(server.calls.filter((c) => c.path === "/admin/v1/accounts").length).toBe(1);
  expect(await violations(page)).toEqual([]);
});

test("Kiosk hataları: the badge, a search by code, and the operator's limit reset; an auditor reads only", async ({ page }) => {
  await page.goto(`${server.origin}/giris/`);
  await signIn(page);
  // The grouped menu of the admin redesign (on-site spec 7983156093): the count is the link's .onp-nav__count.
  const link = page.getByRole("link", { name: /^Kiosk hataları,\s*Bugün 2 kiosk hatası$/ });
  await expect(link.locator(".onp-nav__count")).toHaveText("2", { timeout: 30_000 });
  await link.click();
  await expect(page.getByRole("heading", { level: 1, name: "Kiosk hataları" })).toBeVisible();
  const table = page.getByRole("table", { name: "Kiosk hataları" });
  await expect(table.getByRole("row")).toHaveCount(3);
  await expect(page.getByText("Şu anda bekliyor (41 sn)")).toBeVisible();
  await axe(page);
  await shot(page, "kiosk-errors");
  await page.getByLabel("Kod ara").fill("b-7k3q");
  await page.getByRole("button", { name: "Uygula" }).click();
  await expect(page).toHaveURL(/q=b-7k3q/);
  await expect(table.getByRole("row")).toHaveCount(2);
  await expect(table.getByText("B-7K3Q")).toBeVisible();
  await page.getByRole("button", { name: "Bu kiosk için sınırı sıfırla" }).click();
  await expect(page.getByText(/Sınır sıfırlandı: yonetici-a/)).toBeVisible();
  await expect(page.getByText("Şu anda sorgu yapabilir")).toBeVisible();
  expect(server.calls.filter((c) => c.path === "/admin/v1/kiosk-errors/reset-limit").map((c) => [c.method, c.csrf])).toEqual([["POST", true]]);
  await axe(page);

  await page.getByRole("button", { name: "Çıkış" }).click();
  const auditor = server.addAccount("denetci-k", ["auditor"], { password: PASSWORD });
  await signIn(page, "denetci-k", PASSWORD, totp(auditor.secret!));
  await page.goto(`${server.origin}/kiosk-hatalari/`);
  await expect(page.getByRole("table", { name: "Kiosk hataları" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Bu kiosk için sınırı sıfırla" })).toHaveCount(0);
  await expect(page.getByText("Sıfırlamayı yalnızca platform operatörü yapabilir.")).toBeVisible();
  await axe(page);
  expect(await violations(page)).toEqual([]);
});

test("the console's cloud screens are not reachable on the pod", async ({ page }) => {
  await page.goto(`${server.origin}/giris/`);
  await signIn(page);
  await expect(page).toHaveURL(`${server.origin}/`);
  // On-site spec A: a cloud screen's address is a real 404 on the pod, not a redirect.
  await page.goto(`${server.origin}/kapasite/`);
  await expect(page.getByRole("heading", { level: 1, name: "Bu sayfa yok" })).toBeVisible();
  expect(server.calls.every((c) => c.path.startsWith("/admin/v1/"))).toBe(true);
});

test("records: a records viewer checks what was written, opens one row and sees its page locked", async ({ page }) => {
  const viewer = server.addAccount("kayit-a", ["records_viewer"], { password: PASSWORD });
  await page.goto(`${server.origin}/kayitlar/`);
  await signIn(page, "kayit-a", PASSWORD, totp(viewer.secret!));
  await expect(page).toHaveURL(`${server.origin}/kayitlar/`);
  await expect(page.getByRole("heading", { level: 1, name: "Kayıtlar" })).toBeVisible();
  // The role opens the records and nothing of the management.
  await expect(page.getByRole("link", { name: "Kayıtlar" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("link", { name: "Hesaplar" })).toHaveCount(0);
  // The list opens on the last 24 hours (the shared date filter); the made-up visits are a few days older.
  await expect(page.getByLabel("Aralık")).toHaveValue("24h");
  await page.getByLabel("Başlangıç").fill("2026-12-01");
  await page.getByLabel("Bitiş").fill("2026-12-31");
  await page.getByRole("button", { name: "Uygula", exact: true }).click();
  await expect(page).toHaveURL(/\/kayitlar\/\?.*from=2026-12-01/);
  const table = page.getByRole("table");
  await expect(table.getByRole("row")).toHaveCount(4);
  await expect(table.getByRole("row", { name: /0b7e4a51/ })).toContainText("*********47 · D. K.");
  await expect(page.locator("body")).not.toContainText("10000000147");
  await axe(page);
  await shot(page, "07-records");

  // A filter is the page address; the list asks the API with it.
  await page.getByLabel("Kırmızı").selectOption("true");
  await page.getByRole("button", { name: "Uygula", exact: true }).click();
  await expect(page).toHaveURL(/\/kayitlar\/\?.*red=true/);
  await expect(table.getByRole("row")).toHaveCount(2);
  expect(server.calls.some((c) => c.method === "GET" && c.path === "/admin/v1/previsit")).toBe(true);

  // The row opens a side drawer with its fields; the whole row is one press further.
  await table.getByRole("button", { name: "Ayrıntıyı aç: 0b7e4a51" }).click();
  const drawer = page.getByRole("dialog", { name: "Kayıt 0b7e4a51" });
  await expect(drawer).toContainText("Kardiyoloji");
  await axe(page);
  await drawer.getByRole("link", { name: "Kaydı aç: 0b7e4a51" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Kayıt 0b7e4a51" })).toBeVisible();
  await expect(page.getByLabel("Form JSON (son revizyon)")).toContainText('"rf_chest_pain"');
  await axe(page);
  await page.getByRole("tab", { name: "Sayfa" }).click();
  const frame = page.frameLocator("iframe.onp-frame");
  await expect(frame.getByRole("heading", { name: "Ön vizit formu" })).toBeVisible();
  // The stored page's script does not run.
  await expect(frame.locator("#betik")).toHaveText("Betik çalışmadı.");
  await expect(page.locator("iframe.onp-frame")).toHaveAttribute("sandbox", "");
  await axe(page);
  await page.locator("iframe.onp-frame").scrollIntoViewIfNeeded();
  await shot(page, "07b-records-page", false);

  await page.getByRole("button", { name: "Tam kimliği göster" }).click();
  await expect(page.locator(".onp-facts")).toContainText("TC 10000000147 · Deneme Kişi");
  const reveal = server.calls.find((c) => c.method === "POST" && c.path.endsWith("/reveal"));
  expect(reveal?.csrf).toBe(true);
  await page.getByRole("link", { name: "Kayıt listesine dön" }).click();
  await expect(page).toHaveURL(/\/kayitlar\/\?.*red=true/);
  // Nothing else of the API was asked (but the reminders, the side menu's live counts and the kiosk-error count), and nothing was written.
  const asked = (p: string) =>
    p.startsWith("/admin/v1/auth/") || p.startsWith("/admin/v1/previsit") || p === "/admin/v1/telemetry/alerts" || p === "/admin/v1/catalogue/media/missing" || p === "/admin/v1/catalogue/alerts" || p === "/admin/v1/kiosk-errors/summary" || p === "/admin/v1/telemetry/endpoints" || p.startsWith("/admin/v1/line-reports");
  expect(server.calls.every((c) => asked(c.path))).toBe(true);
  expect(server.calls.filter((c) => c.method === "PUT" || c.method === "DELETE")).toEqual([]);
  expect(await violations(page)).toEqual([]);
});

test("RB-57: Satır bildirimleri by line, and the booth's “Ses yok” alert on Bağlantılar", async ({ page }) => {
  await page.goto(`${server.origin}/`);
  await signIn(page);
  // The panel opens on Genel bakış (admin redesign, on-site spec 7983156093).
  await expect(page).toHaveURL(`${server.origin}/`);
  await page.goto(`${server.origin}/bildirimler/`);
  const card = page.locator(".onp-report-line").first();
  await expect(card.getByRole("heading", { name: "Göğüs ağrısı" })).toBeVisible();
  await expect(card.getByLabel("4 bildirim")).toHaveText("4");
  await expect(card).toContainText("Ses yok: 3");
  await expect(card.locator("audio")).toHaveAttribute("src", /\/admin\/v1\/catalogue\/media\/file\/voice\/a{64}$/);
  await expect(card.getByRole("link", { name: "Katalogda aç" })).toHaveAttribute("href", "/sorular/?department=dahiliye&item=chest_pain_present");
  await expect(card.getByRole("button", { name: "Bu satırı yeniden üret" })).toBeVisible();
  await axe(page);
  await shot(page, "rb57-line-reports");
  await card.getByRole("button", { name: "Tümü ele alındı" }).click();
  await expect(card.getByRole("button", { name: "Yeniden aç" })).toBeVisible();
  expect(server.calls.some((c) => c.method === "POST" && c.path.endsWith(`/line-reports/lines/${"f".repeat(32)}/handled`) && c.csrf)).toBe(true);

  await page.goto(`${server.origin}/baglantilar/`);
  const alert = page.locator("[data-booth-alert='alarm']");
  await expect(alert).toContainText("son 1 saatte 3");
  await expect(alert.getByRole("link", { name: "Satır bildirimleri" })).toHaveAttribute("href", "/bildirimler/?view=lines&category=no_sound");
  await expect(page.getByRole("row", { name: /Yazıyı konuşmaya çevirme/ })).toContainText("Kabin: ses yok (3)");
  await axe(page);
  await shot(page, "rb57-connections-tts-alert");
});
