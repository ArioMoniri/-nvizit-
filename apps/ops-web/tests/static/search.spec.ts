import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * The admin panel's global search in the static export behind the pod's gateway rules: `/` and Ctrl+K,
 * settings found folded and opened at their row, grouped API results with counts and the keyboard, the
 * search kept in the address across a reload, a T.C. number refused before anything is sent, and the
 * record filters of a records viewer. The API's `/admin/v1/search` is answered here from made-up results
 * (the API's own behaviour is tested in services/api/tests/test_admin_search.py). Accounts are made up.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const PASSWORD = "deneme parolasi bir iki";
/** Set to a directory to keep screenshots (2x). */
const SHOTS = process.env.ONVIZIT_SEARCH_SHOTS ?? process.env.ONVIZIT_ADMIN_SHOTS;

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.beforeEach(async ({ page }) => {
  server.reset();
  await page.addInitScript(CSP_PROBE);
});
test.use({ deviceScaleFactor: SHOTS ? 2 : 1 });
// Sign-in, several searches, reloads and 2x screenshots in one test.
test.describe.configure({ timeout: 180_000 });

const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`), animations: "disabled", timeout: 60_000 });
};
async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

async function signIn(page: Page, username: string, roles: string[], at = "/ayarlar/") {
  const { secret } = server.addAccount(username, roles, { password: PASSWORD });
  await page.goto(`${server.origin}${at}`);
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret!));
  // Six digits send the form by themselves (on-site spec D1): no press of "Giriş yap".
  await expect(page).toHaveURL(`${server.origin}${at}`);
  await expect(page.getByRole("button", { name: /^Ara/ })).toBeVisible();
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
}

const RECORD = "0b7e4a51-0000-4000-8000-00000000000a";
const ANSWERS: Record<string, unknown> = {
  angina: {
    groups: [
      {
        source: "icd",
        count: 3,
        more: false,
        results: [
          { source: "icd", ref: "icd10:I20", title: "I20 Angina pektoris", detail: "ICD-10", href: "/icd/?hl=icd:icd10:I20" },
          { source: "icd", ref: "icd10:I20.9", title: "I20.9 Angina pektoris, tanımlanmamış", detail: "ICD-10", href: "/icd/?hl=icd:icd10:I20.9" },
          { source: "icd", ref: "icd11:BA40", title: "BA40 Angina pektoris", detail: "ICD-11", href: "/icd/?hl=icd:icd11:BA40" },
        ],
      },
      {
        source: "question",
        count: 1,
        more: false,
        results: [{ source: "question", ref: "kardiyoloji:chest_pain", title: "Göğüs ağrısı", detail: "Kardiyoloji · Göğsünüzde ağrı var mı?", href: "/sorular/?department=kardiyoloji&item=chest_pain", department: "kardiyoloji" }],
      },
    ],
  },
  red: {
    audited: true,
    groups: [
      {
        source: "record",
        count: 1,
        more: false,
        results: [{ source: "record", ref: RECORD, title: "0b7e4a51", detail: "2026-12-22 · Kardiyoloji", href: `/kayitlar/?id=${RECORD}`, clinical_severity: "red", completion: "incomplete", department: "kardiyoloji" }],
      },
    ],
  },
};

/** The API's search, answered from {@link ANSWERS}; every body it was sent is kept. */
async function fakeSearch(page: Page) {
  const bodies: Array<Record<string, unknown>> = [];
  await page.route("**/admin/v1/search/facets", (route: Route) =>
    route.fulfill({ json: { sources: [], patient_sources: ["record"], departments: [{ code: "kardiyoloji", name: "Kardiyoloji" }, { code: "dahiliye", name: "Dahiliye" }] } }),
  );
  await page.route("**/admin/v1/search", async (route: Route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    bodies.push(body);
    const key = body.severity === "red" ? "red" : String(body.q ?? "").toLowerCase();
    const answer = (ANSWERS[key] as Record<string, unknown> | undefined) ?? { groups: [] };
    await route.fulfill({ json: { total: 0, refused: null, audited: false, took_ms: 23.5, filters: {}, ...answer } });
  });
  return bodies;
}

const dialog = (page: Page) => page.getByRole("dialog", { name: "Panelde ara" });
const box = (page: Page) => page.getByRole("combobox", { name: "Aranacak sözcük, kod ya da kimlik" });
const results = (page: Page) => page.getByRole("listbox", { name: "Sonuçlar" });

test("a setting found folded opens at its row, marked, and the mark survives a reload", async ({ page }) => {
  await fakeSearch(page);
  await signIn(page, "yonetici-s", ["platform_operator"]);
  await page.keyboard.press("/");
  await expect(dialog(page)).toBeVisible();
  await expect(box(page)).toBeFocused();
  await box(page).fill("baglanti turu");
  const settings = results(page).getByRole("group", { name: /Ayarlar/ });
  await expect(settings.getByRole("option").first()).toContainText("Bağlantı türü");
  await expect(settings.getByRole("option").first()).toContainText("access.scheme");
  await axe(page);
  await shot(page, "search-01-settings-folded");
  await box(page).fill("tts.wire");
  await expect(settings.getByRole("option").first()).toContainText("tts.wire");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/ayarlar\/\?hl=setting%3Atts\.wire$/);
  const row = page.locator('[data-key="tts.wire"]');
  await expect(row).toHaveClass(/gs-hit/);
  await expect(row).toBeInViewport();
  await shot(page, "search-02-setting-row-marked");
  await page.reload();
  await expect(page.locator('[data-key="tts.wire"]')).toHaveClass(/gs-hit/);
  await axe(page);
});

test("grouped results with counts, the keyboard, and the search kept in the address", async ({ page }) => {
  const bodies = await fakeSearch(page);
  await signIn(page, "yonetici-g", ["platform_operator"], "/formlar/");
  await page.keyboard.press("Control+k");
  await box(page).fill("angina");
  const icd = results(page).getByRole("group", { name: /ICD kodları/ });
  await expect(icd.getByRole("option")).toHaveCount(3);
  await expect(results(page).getByRole("group", { name: /Sorular/ }).getByRole("option")).toHaveCount(1);
  await expect(dialog(page).getByRole("status").first()).toContainText("4 sonuç");
  // The query went in a POST body, never in an address.
  expect(bodies.at(-1)).toMatchObject({ q: "angina" });
  await expect(page).toHaveURL(/\/formlar\/\?ara=angina$/);
  // The questions come before the codes; the first result is active, the arrow moves to the first code.
  const question = results(page).getByRole("group", { name: /Sorular/ }).getByRole("option");
  await expect(question).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowDown");
  await expect(icd.getByRole("option").first()).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowDown");
  await expect(icd.getByRole("option").nth(1)).toHaveAttribute("aria-selected", "true");
  await axe(page);
  await shot(page, "search-03-grouped-results");
  // A reload opens the same search.
  await page.reload();
  await expect(dialog(page)).toBeVisible();
  await expect(box(page)).toHaveValue("angina");
  await expect(icd.getByRole("option")).toHaveCount(3);
  // A filter is part of the address too.
  await dialog(page).getByLabel("Tür").selectOption("icd");
  await expect(page).toHaveURL(/ara=angina&ara_tur=icd/);
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toHaveCount(0);
  await expect(page).toHaveURL(/\/formlar\/$/);
  await expect(page.getByRole("button", { name: /^Ara/ })).toBeFocused();
});

test("a records viewer: a T.C. number is refused before anything is sent; rows are listed by filters", async ({ page }) => {
  const bodies = await fakeSearch(page);
  await signIn(page, "kayit-s", ["records_viewer"], "/kayitlar/");
  await page.getByRole("button", { name: /^Ara/ }).click();
  await expect(dialog(page).getByText(/ad ya da T\.C\. ile asla/)).toBeVisible();
  await box(page).fill("10000000147");
  await expect(dialog(page).getByText(/T\.C\. kimlik numarasıyla arama yapılmaz/)).toBeVisible();
  await page.waitForTimeout(400);
  expect(bodies).toHaveLength(0);
  expect(page.url()).not.toContain("10000000147");
  await axe(page);
  await shot(page, "search-04-tc-refused");
  await box(page).fill("");
  await dialog(page).getByLabel("Kırmızı").selectOption("red");
  const records = results(page).getByRole("group", { name: /Kayıtlar/ });
  await expect(records.getByRole("option")).toHaveCount(1);
  await expect(records.getByRole("option")).toContainText("kırmızı");
  await expect(dialog(page).getByText(/denetim kaydına yazıldı/)).toBeVisible();
  expect(bodies.at(-1)).toMatchObject({ q: "", severity: "red" });
  await axe(page);
  await shot(page, "search-05-records-by-filter");
  // The viewer is offered no type it cannot open.
  await expect(dialog(page).getByLabel("Tür").locator("option", { hasText: "Hesaplar" })).toHaveCount(0);
  await expect(dialog(page).getByLabel("Tür").locator("option", { hasText: "Görüşme izleri" })).toHaveCount(0);
  await records.getByRole("option").click();
  await expect(page).toHaveURL(new RegExp(`/kayitlar/\\?id=${RECORD}$`));
});
