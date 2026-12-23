import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * Soru yönetimi (question management) in the static admin panel behind the pod's gateway rules. Sign-in is the
 * stand-in of tests/static/panelServer.ts; the question routes answer from tests/fixtures/qadmin, which are
 * answers of the real API (signed pack wording and hashes, no patient data). Accounts are made up.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const FIXTURES = join(process.cwd(), "tests/fixtures/qadmin");
const PASSWORD = "deneme parolasi bir iki";
/** Set to a directory to keep screenshots (2x). */
const SHOTS = process.env.ONVIZIT_ADMIN_SHOTS;

const fixture = (name: string) => JSON.parse(readFileSync(join(FIXTURES, `${name}.json`), "utf-8")) as unknown;
type Sent = { method: string; path: string; body: unknown; csrf: string | null };

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.use({ deviceScaleFactor: SHOTS ? 2 : 1, viewport: { width: 1360, height: 1000 } });

const shot = async (page: Page, name: string, fullPage = false) => {
  if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage });
};
async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

async function signIn(page: Page, username: string, roles: string[]) {
  server.reset();
  const secret = server.addAccount(username, roles, { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  // Six digits send the form by themselves (on-site spec D1): no press of "Giriş yap".
  // The dashboard reads its series first; on a busy runner that takes more than the default five seconds.
  await expect(page.getByRole("heading", { level: 1, name: "Genel bakış" })).toBeVisible({ timeout: 20_000 });
}

/** The question routes of the API, answered from the fixtures; every request is kept (bodies too). */
async function questionRoutes(page: Page, replies: Record<string, unknown> = {}): Promise<Sent[]> {
  const sent: Sent[] = [];
  await page.route("**/admin/v1/catalogue/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.replace("/admin/v1/catalogue/", "");
    if (path === "media/missing") return route.continue();
    sent.push({ method: req.method(), path, body: req.postDataJSON?.() ?? null, csrf: req.headers()["x-csrf"] ?? null });
    const reply = replies[`${req.method()} ${path}`];
    const body =
      reply ??
      (path === "departments"
        ? fixture("departments")
        : path.endsWith("/tree")
          ? fixture("tree")
          : path.endsWith("/structure")
            ? fixture("structure")
            : path === "alerts"
              ? fixture("alerts")
              : path === "clips"
                ? fixture("clips")
                : null);
    if (body === null) return route.fulfill({ status: 404, json: { error: { code: "not_found", message_tr: "Yok.", retryable: false } } });
    return route.fulfill({ status: 200, json: body, headers: { "Cache-Control": "no-store" } });
  });
  return sent;
}

test("the question tree: sections, modules, red flags, signed status, hashes and clip status", async ({ page }) => {
  await signIn(page, "yazar-a", ["content_author"]);
  const sent = await questionRoutes(page);
  // On-site spec C3: one Sorular page; the tree is its "Soru ağacı" view.
  await page.getByRole("link", { name: "Sorular" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Sorular" })).toBeVisible();
  await page.getByRole("radio", { name: "Soru ağacı" }).click();
  await expect(page).toHaveURL(/gorunum=agac/);
  const head = page.getByRole("region", { name: "Paket" });
  await expect(head.getByText("İmzalı paket", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: /^Modül: / })).toContainText("t_chest_pain");
  // A red-flag question opened: its lines with hashes and clip status, and what opens it.
  const red = page.getByRole("region", { name: /^Modül: / }).locator(".qa-item--red").first();
  await red.locator("summary").click();
  await expect(red.getByText("Bu soruyu açan:")).toBeVisible();
  await axe(page);
  await shot(page, "qa-01-tree");
  const smoking = page.locator(".qa-item", { hasText: "Sigara" }).first();
  await smoking.locator("summary").click();
  await expect(smoking.getByText(/onaylanan özet/)).toBeVisible();
  await smoking.scrollIntoViewIfNeeded();
  await axe(page);
  await shot(page, "qa-02-tree-line");
  await page.getByRole("radio", { name: "Kırmızı bayrak" }).click();
  await expect(page.locator(".qa-item.is-off")).toHaveCount(0);
  expect(sent.every((s) => s.method === "GET")).toBe(true);
  expect(await page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations)).toEqual([]);
});

test("the edit and sign step: a structure draft with its diff, checks, role, time and hash", async ({ page }) => {
  await signIn(page, "onayci-a", ["clinical_approver"]);
  const sent = await questionRoutes(page, { "GET departments/dahiliye/structure": fixture("structure_dahiliye") });
  await page.goto(`${server.origin}/soru-yonetimi/?department=kardiyoloji&view=changes`);
  const draft = page.getByRole("region", { name: "Taslak" });
  await expect(draft.getByText("Protokol denetimleri geçti")).toBeVisible();
  await draft.getByRole("button", { name: "İmzaya geç" }).click();
  const step = draft.getByRole("group", { name: /İmza adımı/ });
  await expect(step).toContainText("Klinik onaylayıcı");
  await step.getByRole("checkbox", { name: /Farkı okudum/ }).check();
  await axe(page);
  await step.scrollIntoViewIfNeeded();
  await shot(page, "qa-03-sign-step");
  await step.getByRole("button", { name: "İmzala" }).click();
  await expect.poll(() => sent.filter((s) => s.method === "POST" && s.path.endsWith("/structure/sign")).length).toBe(1);
  const sign = sent.find((s) => s.path.endsWith("/structure/sign"))!;
  expect(sign.csrf).toBeTruthy();
  expect(sign.body).toEqual({ revision_sha256: (fixture("structure") as { draft: { revision_sha256: string } }).draft.revision_sha256 });

  // A draft that would hide a red flag (P10) is shown with its failing check and cannot be signed.
  await page.goto(`${server.origin}/soru-yonetimi/?department=dahiliye&view=changes`);
  const failing = page.getByRole("region", { name: "Taslak" });
  await expect(failing.getByRole("alert")).toContainText("P10: bu kırmızı bayrak artık sorulamaz (coughing_blood)");
  await expect(failing.getByRole("button", { name: "İmzaya geç" })).toBeDisabled();
  await axe(page);
  await shot(page, "qa-04-p10-refused");
});

test("tracking: the dashboard card, the reminder on every page, the alert lists and the clip kit", async ({ page }) => {
  await signIn(page, "yazar-b", ["content_author"]);
  const sent = await questionRoutes(page, {
    "POST clips/request": { format: "onvizit.clip-request", version: 1, request_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d", lines: [{ line_id: "a".repeat(64) }] },
    "POST clips/delta": { kit_id: "k1", accepted: 1, refused: 0, results: [{ line_id: "a".repeat(64), kind: "voice", key: "item:smoking:text", status: "accepted", reason: null }] },
  });
  await page.reload();
  // The reminder is in the notifications of every page (the bell), not a banner over it.
  await page.getByRole("button", { name: /^Bildirimler: \d/ }).click();
  await expect(page.getByRole("note", { name: "Soru yönetimi uyarısı" })).toContainText("imza bekleyen taslak");
  // The old address opens where the alerts live now: Sorular › İmza ve geçmiş.
  await page.goto(`${server.origin}/soru-yonetimi/?view=alerts`);
  await expect(page).toHaveURL(/\/sorular\/\?.*sekme=imza/);
  await expect(page.getByRole("tab", { name: "İmza ve geçmiş" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("region", { name: "Uyarı özeti" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Protokol denetiminden geçmeyen" })).toContainText("coughing_blood");
  await axe(page);
  await shot(page, "qa-05-alerts", true);
  await page.getByRole("tab", { name: "Ses ve video" }).click();
  const outdated = page.getByRole("region", { name: "Klibi güncel olmayan satırlar" });
  await expect(outdated.getByText("Klip güncel değil")).toBeVisible();
  const download = page.waitForEvent("download");
  await outdated.getByRole("button", { name: "Klip talebi dışa aktar" }).click();
  expect((await download).suggestedFilename()).toBe("klip-talebi-0193d2c4.json");
  await page.getByLabel("Medya paketi (JSON)").setInputFiles({ name: "medya.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify({ format: "onvizit.media-delta", version: 1, request_id: "x", items: [] })) });
  await expect(page.getByRole("status").filter({ hasText: "1 dosya alındı" }).first()).toBeVisible();
  await axe(page);
  await shot(page, "qa-06-clips");
  const posts = sent.filter((s) => s.method === "POST").map((s) => s.path);
  expect(posts).toEqual(["clips/request", "clips/delta"]);
  expect(sent.filter((s) => s.method === "POST").every((s) => s.csrf)).toBe(true);
});
