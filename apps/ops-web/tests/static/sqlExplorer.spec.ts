import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * SQL gezgini (the read-only SQL explorer) in the static admin panel behind the pod's gateway rules. Sign-in is
 * the stand-in of tests/static/panelServer.ts; `/admin/v1/sql` answers from tests/fixtures/sql, which are
 * answers of the real API over synthetic rows (the masked views: pseudonyms and lengths, no patient data).
 * Accounts are made up.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const FIXTURES = join(process.cwd(), "tests/fixtures/sql");
const PASSWORD = "deneme parolasi bir iki";
/** Set to a directory to keep screenshots (2x). */
const SHOTS = process.env.ONVIZIT_ADMIN_SHOTS;

const fixture = (name: string) => JSON.parse(readFileSync(join(FIXTURES, `${name}.json`), "utf-8")) as Record<string, unknown>;
type Sent = { method: string; path: string; body: unknown; csrf: string | null };

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.use({ deviceScaleFactor: SHOTS ? 2 : 1, viewport: { width: 1440, height: 1000 } });
// Each test signs in, runs several queries and axe over a page with every view in the tree.
test.setTimeout(150_000);

const shot = async (page: Page, name: string, fullPage = false) => {
  if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage });
};
async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}
const violations = (page: Page) => page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations);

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
  // The panel opens on Genel bakış (admin redesign, on-site spec 7983156093).
  await expect(page.getByRole("heading", { level: 1, name: "Genel bakış" })).toBeVisible({ timeout: 20_000 });
}

/** The explorer's routes: the schema and results from the fixtures, saved queries and history in memory. */
async function sqlRoutes(page: Page): Promise<Sent[]> {
  const sent: Sent[] = [];
  const saved: Array<Record<string, unknown>> = [];
  const history: Array<Record<string, unknown>> = [];
  let n = 0;
  await page.route("**/admin/v1/sql/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.replace("/admin/v1/sql/", "");
    const body = (req.postDataJSON?.() ?? null) as { sql?: string; name?: string } | null;
    sent.push({ method: req.method(), path, body, csrf: req.headers()["x-csrf"] ?? null });
    const reply = (status: number, json: unknown) => route.fulfill({ status, json, headers: { "Cache-Control": "no-store" } });
    if (path === "schema") return reply(200, fixture("schema"));
    if (path === "query") {
      const sql = body?.sql ?? "";
      const name = /pg_sleep/.test(sql) ? "rejected" : /public\./.test(sql) ? "denied" : /tc_ref/.test(sql) ? "rows" : "by_department";
      // The fixture names the query it answers (`sql`); the API's answer does not carry it.
      const kept = Object.entries(fixture(name)).filter(([key]) => key !== "sql");
      const answer = { ...Object.fromEntries(kept), audit_id: ++n } as { status: string; row_count: number; duration_ms: number; audit_id: number };
      history.unshift({ id: n, at: new Date().toISOString(), sql, status: answer.status, rows: answer.row_count, duration_ms: answer.duration_ms });
      return reply(answer.status === "ok" ? 200 : 422, answer);
    }
    if (path === "history") return reply(200, { items: history });
    if (path === "saved" && req.method() === "GET") return reply(200, { items: saved });
    if (path === "saved" && req.method() === "POST") {
      const item = { id: `s${saved.length + 1}`, name: body?.name, sql: body?.sql, created_at: new Date().toISOString(), updated_at: new Date().toISOString() };
      saved.push(item);
      return reply(201, item);
    }
    return reply(404, { error: { code: "not_found", message_tr: "Yok.", retryable: false } });
  });
  return sent;
}

async function openExplorer(page: Page) {
  await page.getByRole("navigation", { name: "Önvizit Yönetim bölümleri" }).getByRole("link", { name: "SQL gezgini", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "SQL gezgini" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^previsit_record \d+ maskeli$/ })).toBeVisible();
}

const editor = (page: Page) => page.getByRole("textbox", { name: "SQL sorgusu" });

test("the schema tree, a query run from the keyboard and its rows, light theme", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await signIn(page, "denetci-a", ["auditor"]);
  const sent = await sqlRoutes(page);
  const elsewhere: string[] = [];
  page.on("request", (r) => {
    if (!r.url().startsWith(server.origin) && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) elsewhere.push(r.url());
  });
  await openExplorer(page);
  await page.getByRole("button", { name: /^previsit_record \d+ maskeli$/ }).click();
  await expect(page.getByText("tc_ref", { exact: true })).toBeVisible();
  await expect(page.getByText("Anahtarlı özet (16 hane): aynı değer aynı özeti verir; değerin kendisi görünmez.").first()).toBeVisible();

  // Ctrl+Enter in the editor runs the query; the grid shows the rows.
  await editor(page).click();
  await page.keyboard.press("Control+Enter");
  const grid = page.getByRole("grid", { name: "Sorgu sonucu" });
  await expect(grid.getByRole("row")).toHaveCount(7);
  await expect(page.locator(".sqlx-status")).toHaveText(/6 satır/);
  const q = sent.find((s) => s.path === "query")!;
  expect(q.method).toBe("POST");
  expect(q.csrf).toBeTruthy();
  expect((q.body as { sql: string }).sql).toContain("FROM previsit_record");

  // Sort by a header, then move through the cells with the keyboard.
  await grid.getByRole("columnheader", { name: /^n/ }).getByRole("button").click();
  await expect(grid.getByRole("columnheader", { name: /^n/ })).toHaveAttribute("aria-sort", "ascending");
  await grid.getByRole("gridcell").first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(grid.locator('[data-cell="2:0"]')).toBeFocused();
  await axe(page);
  await shot(page, "sql-01-light-result");
  expect(await violations(page)).toEqual([]);
  expect(elsewhere).toEqual([]);
});

test("autocomplete of the masked views and their columns", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await signIn(page, "denetci-b", ["auditor"]);
  await sqlRoutes(page);
  await openExplorer(page);
  await editor(page).click();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("SELECT previsit_record.pat");
  await page.keyboard.press("Control+Space");
  const options = page.getByRole("listbox");
  await expect(options).toBeVisible();
  await expect(options.getByRole("option", { name: /patient_story_chars/ })).toBeVisible();
  await shot(page, "sql-02-autocomplete");
  await page.keyboard.press("Escape");
  await page.keyboard.press("Control+a");
  await page.keyboard.type("SELECT * FROM prev");
  await page.keyboard.press("Control+Space");
  await expect(page.getByRole("listbox").getByRole("option", { name: /previsit_record/ }).first()).toBeVisible();
  await page.keyboard.press("Escape");
  // Tab leaves the editor (no keyboard trap).
  await page.keyboard.press("Tab");
  await expect(editor(page)).not.toBeFocused();
  expect(await violations(page)).toEqual([]);
});

test("a refused query and a denied table are explained, audited and in the history", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await signIn(page, "yonetici-a", ["platform_operator"]);
  await sqlRoutes(page);
  await openExplorer(page);
  await editor(page).click();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("SELECT pg_sleep(30);");
  await page.getByRole("button", { name: "Çalıştır" }).click();
  const alert = page.locator(".sqlx-error");
  await expect(alert).toHaveAttribute("role", "alert");
  await expect(alert).toContainText("Bu işlev gezginin izin listesinde yok.");
  await expect(alert).toContainText("pg_sleep");
  await expect(page.getByRole("grid")).toHaveCount(0);
  await axe(page);
  await shot(page, "sql-03-refused");

  await editor(page).click();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("SELECT * FROM public.previsit_record;");
  await page.keyboard.press("Control+Enter");
  await expect(page.locator(".sqlx-error")).toContainText("permission denied for table previsit_record");
  await page.getByRole("tab", { name: "Geçmiş" }).click();
  const panel = page.getByRole("tabpanel", { name: "Geçmiş" });
  await expect(panel.getByText("Reddedildi")).toBeVisible();
  await expect(panel.getByText("SELECT pg_sleep(30);")).toBeVisible();
  await axe(page);
  await shot(page, "sql-04-history");
});

test("dark theme, CSV and JSON export from the browser, and a saved query", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await signIn(page, "yonetici-b", ["platform_operator"]);
  const sent = await sqlRoutes(page);
  await openExplorer(page);
  await page.getByRole("button", { name: "Koyu tema" }).click();
  await expect(page.getByRole("button", { name: "Koyu tema" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "previsit_record için SELECT sorgusunu düzenleyiciye yaz" }).click();
  await editor(page).click();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("SELECT id, tc_ref, appointment_id_ref, visit_date, department, status, red, patient_story_chars, written_at FROM previsit_record ORDER BY visit_date DESC LIMIT 100;");
  await page.keyboard.press("Control+Enter");
  const grid = page.getByRole("grid", { name: "Sorgu sonucu" });
  await expect(grid.getByRole("row")).toHaveCount(15);
  await axe(page);
  await shot(page, "sql-05-dark-rows");

  const [csv] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "CSV indir" }).click()]);
  expect(csv.suggestedFilename()).toMatch(/^onvizit-sql-\d{8}T\d{6}Z\.csv$/);
  const csvText = readFileSync((await csv.path())!, "utf-8");
  expect(csvText.split("\r\n")[0]).toBe("id,tc_ref,appointment_id_ref,visit_date,department,status,red,patient_story_chars,written_at");
  expect(csvText.split("\r\n").filter(Boolean)).toHaveLength(15);
  const [json] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "JSON indir" }).click()]);
  const rows = JSON.parse(readFileSync((await json.path())!, "utf-8")) as Array<Record<string, unknown>>;
  expect(rows).toHaveLength(14);
  expect(Object.keys(rows[0]!)).toContain("tc_ref");
  expect(String(rows[0]!.tc_ref)).toMatch(/^[0-9a-f]{16}$/);

  await page.getByLabel("Bu sorguyu şu adla kaydet").fill("Son 100 kayıt");
  await page.getByRole("button", { name: "Kaydet" }).click();
  await expect(page.getByRole("button", { name: "Son 100 kayıt kayıtlı sorgusunu sil" })).toBeVisible();
  const save = sent.find((s) => s.method === "POST" && s.path === "saved")!;
  expect(save.csrf).toBeTruthy();
  expect((save.body as { name: string }).name).toBe("Son 100 kayıt");
  await axe(page);
  await shot(page, "sql-06-dark-saved");
  // Exports were made in this page: nothing but the API was asked.
  expect(sent.filter((s) => s.path !== "schema" && s.path !== "query" && s.path !== "saved" && s.path !== "history")).toEqual([]);
  expect(await violations(page)).toEqual([]);
});

test("the content roles and the records viewer have no explorer", async ({ page }) => {
  await signIn(page, "yazar-a", ["content_author", "records_viewer"]);
  await expect(page.getByRole("navigation", { name: "Önvizit Yönetim bölümleri" }).getByRole("link", { name: "Kayıtlar" })).toBeVisible();
  await expect(page.getByRole("link", { name: "SQL gezgini" })).toHaveCount(0);
  await page.goto(`${server.origin}/veritabani/`);
  await expect(page.getByText("Bu sayfa için yetkiniz yok")).toBeVisible();
  await axe(page);
});
